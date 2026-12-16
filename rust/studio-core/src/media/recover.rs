//! Results left on the device (media.py Media.recover): a finished clip or song the studio never saved (it restarted
//! mid-render, or another studio made it) is pulled into the gallery. device_seen.json lists every device id the studio
//! saved, deleted or skipped; the first look only records what's there, so the device's history is never imported.

use std::collections::BTreeSet;
use std::time::Duration;

use serde_json::{json, Value};

use super::py_round;
use crate::device::{self, quote};
use crate::settings::Target;
use crate::{jobs::now, AppState};

/// Songs and loops older than this are never pulled from the device.
const MUSIC_SECONDS: f64 = 24.0 * 3600.0;

fn new_id() -> String {
    uuid::Uuid::new_v4().simple().to_string()[..12].to_string()
}

/// The list a gateway endpoint answers; empty when the firmware lacks it (404); None when it can't be read.
async fn device_list(state: &AppState, to: &Target, path: &str, key: &str) -> Option<Vec<Value>> {
    let (code, res) = device::call(state, "GET", path, None, 20, Some((&to.url, &to.key))).await;
    if code == 404 {
        return Some(vec![]);
    }
    let items = res
        .get(key)
        .and_then(Value::as_array)
        .filter(|_| code == 200)?;
    Some(items.iter().filter(|x| x.is_object()).cloned().collect())
}

/// Ids of the music sessions on the device now, or None when it can't say.
pub async fn session_ids(state: &AppState, to: &Target) -> Option<BTreeSet<String>> {
    if to.url.is_empty() {
        return None;
    }
    let sessions = device_list(state, to, "/v1/music/sessions", "sessions").await?;
    Some(
        sessions
            .iter()
            .filter_map(|s| {
                s.get("session_id")
                    .and_then(Value::as_str)
                    .map(String::from)
            })
            .collect(),
    )
}

/// Why a result stayed on the device.
enum Missed {
    /// The device answered that it won't hand it over (0.1.62 keeps songs listed for weeks but answers 404 "not available
    /// in the gateway cache"): a later look won't get it either.
    ForGood,
    /// It couldn't be reached, was busy or failed (5xx), refused the key, or the file couldn't be saved here.
    ForNow,
}

/// A file from the gateway: the bytes of a 200 answer.
async fn fetch(state: &AppState, to: &Target, path: &str, timeout: u64) -> Result<Vec<u8>, Missed> {
    let res = state
        .http
        .get(format!("{}{path}", to.url))
        .bearer_auth(&to.key)
        .timeout(Duration::from_secs(timeout))
        .send()
        .await
        .map_err(|_| Missed::ForNow)?;
    match res.status().as_u16() {
        200 => res
            .bytes()
            .await
            .map(|b| b.to_vec())
            .map_err(|_| Missed::ForNow),
        401 | 403 | 408 | 429 => Err(Missed::ForNow),
        400..=499 => Err(Missed::ForGood),
        _ => Err(Missed::ForNow),
    }
}

/// A number the device sent as a number or as text ("2.29167").
fn num(v: Option<&Value>) -> Option<f64> {
    match v? {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.trim().parse().ok(),
        _ => None,
    }
}

fn when(x: &Value) -> f64 {
    x.get("created_at").and_then(Value::as_f64).unwrap_or(0.0)
}

fn text<'a>(x: &'a Value, k: &str) -> &'a str {
    x.get(k).and_then(Value::as_str).unwrap_or("")
}

/// Save what the Tiiny holds that the gallery doesn't. Skipped while a job has the device (its own clip or session
/// would look unclaimed); the page asks again on its next load.
/// With `check`, only list what's waiting (`{"pending": [{"kind"}…]}`) so the page can say so before a long download (#80).
pub async fn recover(state: &AppState, check: bool) -> Value {
    let nothing = json!({"recovered": [], "baseline": false});
    let to = state.settings.current(); // one snapshot: the address and key this pass uses throughout
    if to.url.is_empty() {
        return nothing;
    }
    let Ok(_device) = state.device_lock.try_lock() else {
        return json!({"recovered": [], "baseline": false, "busy": true});
    };
    let vids = device_list(state, &to, "/v1/videos", "data").await;
    let sessions = device_list(state, &to, "/v1/music/sessions", "sessions").await;
    // The baseline is per device: device_seen.json lists "@device:<id>" for every Tiiny whose history was set aside
    // (older files have none: they belong to the device in use now).
    let marker = format!("@device:{}", to.id.as_deref().unwrap_or(""));
    let seen = state.store.seen_ids();
    let first_look = match &seen {
        None => true,
        Some(s) if s.contains(&marker) => false,
        Some(s) if s.iter().any(|i| i.starts_with("@device:")) => true,
        Some(_) => {
            state.store.mark_seen(std::slice::from_ref(&marker), false);
            false
        }
    };
    let Some(seen) = seen.filter(|_| !first_look) else {
        // first look at this Tiiny: everything there now is history
        let (Some(vids), Some(sessions)) = (vids, sessions) else {
            return nothing;
        };
        let mut ids: Vec<String> = vids
            .iter()
            .filter(|v| text(v, "status") == "completed")
            .filter_map(|v| v.get("id").and_then(Value::as_str))
            .chain(
                sessions
                    .iter()
                    .filter_map(|s| s.get("session_id").and_then(Value::as_str)),
            )
            .map(String::from)
            .collect();
        ids.push(marker);
        state.store.mark_seen(&ids, true);
        return json!({"recovered": [], "baseline": true});
    };
    let mut out = vec![];
    let mut vids: Vec<Value> = vids
        .unwrap_or_default()
        .into_iter()
        .filter(|v| {
            text(v, "status") == "completed"
                && !text(v, "id").is_empty()
                && !seen.contains(text(v, "id"))
        })
        .collect();
    vids.sort_by(|a, b| {
        when(a)
            .partial_cmp(&when(b))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let sessions = sessions.unwrap_or_default();
    // the window is measured from the device's newest session, on the device's own clock (the PC's may differ)
    let newest = sessions.iter().map(when).fold(0.0, f64::max);
    let recent = if newest > 0.0 { newest } else { now() } - MUSIC_SECONDS;
    let mut new: Vec<Value> = sessions
        .into_iter()
        .filter(|s| {
            text(s, "status") == "completed"
                && !text(s, "session_id").is_empty()
                && !seen.contains(text(s, "session_id"))
                && when(s) >= recent
        })
        .collect();
    new.sort_by(|a, b| {
        when(a)
            .partial_cmp(&when(b))
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    if check {
        let pending: Vec<Value> = vids
            .iter()
            .map(|_| json!({"kind": "video"}))
            .chain(
                new.iter()
                    .map(|s| json!({"kind": session_kind(text(s, "model_id"))})),
            )
            .collect();
        return json!({"pending": pending, "baseline": false});
    }
    let mut failed = vec![];
    for v in &vids {
        match recover_video(state, &to, v).await {
            Ok(e) => out.push(e),
            Err(m) => failed.push(missed(state, text(v, "id"), "video", m)),
        }
    }
    for s in &new {
        let kind = session_kind(text(s, "model_id"));
        match recover_session(state, &to, s).await {
            Ok(e) => out.push(e),
            Err(m) => failed.push(missed(state, text(s, "session_id"), kind, m)),
        }
    }
    json!({"recovered": out, "failed": failed, "baseline": false})
}

/// What the page hears about a result left on the device. One the device won't hand over is noted as seen, or every
/// start would find it again and fail again; the rest are tried at the next look.
fn missed(state: &AppState, device_id: &str, kind: &str, why: Missed) -> Value {
    let retry = matches!(why, Missed::ForNow);
    if !retry {
        state.store.mark_seen(&[device_id.to_string()], false);
    }
    json!({"kind": kind, "retry": retry})
}

async fn recover_video(state: &AppState, to: &Target, v: &Value) -> Result<Value, Missed> {
    let vid = text(v, "id");
    let data = fetch(
        state,
        to,
        &format!("/v1/videos/{}/content", quote(vid)),
        600,
    )
    .await?;
    if data.is_empty() {
        return Err(Missed::ForGood);
    }
    let id = new_id();
    let out = super::dated(&format!("{id}-video.mp4"));
    tokio::fs::write(state.store.images.join(&out), data)
        .await
        .map_err(|_| Missed::ForNow)?; // can't write here: it stays on the device for the next look
    let secs = num(v.get("seconds"))
        .filter(|x| x.is_finite())
        .map_or(2, |x| py_round(x).max(1));
    let frames = num(v.get("frames")).unwrap_or(0.0);
    let fps = num(v.get("fps")).filter(|f| *f != 0.0).unwrap_or(24.0);
    let duration = if frames > 0.0 && fps > 0.0 {
        (frames / fps * 10.0).round() / 10.0
    } else {
        secs as f64
    };
    let size = Some(text(v, "size"))
        .filter(|s| !s.is_empty())
        .unwrap_or("832x480");
    let entry = json!({"id": id, "created": now() as i64, "kind": "video", "seconds": 0,
        "params": {"model": text(v, "model"), "prompt": "", "size": size, "seconds": secs, "recovered": true},
        "sources": [], "outputs": [out], "duration": duration});
    if state.store.add_history(entry).is_err() {
        crate::store::shred(&state.store.images.join(&out));
        return Err(Missed::ForNow);
    }
    state.store.mark_seen(&[vid.to_string()], false);
    let _ = device::call(
        state,
        "DELETE",
        &format!("/v1/videos/{}", quote(vid)),
        None,
        30,
        Some((&to.url, &to.key)),
    )
    .await; // the device keeps it an hour otherwise
    Ok(json!({"id": id, "kind": "video"}))
}

fn session_kind(model: &str) -> &'static str {
    if model.contains("Foundation-1") {
        "loop"
    } else {
        "song"
    }
}

async fn recover_session(state: &AppState, to: &Target, s: &Value) -> Result<Value, Missed> {
    let sid = text(s, "session_id");
    let model = text(s, "model_id");
    let mp3 = fetch(
        state,
        to,
        &format!("/v1/music/sessions/{}/download?format=mp3", quote(sid)),
        120,
    )
    .await?;
    if mp3.len() <= 1000 {
        return Err(Missed::ForGood);
    }
    let id = new_id();
    let kind = session_kind(model);
    let out = super::dated(&format!("{id}-{kind}.mp3"));
    tokio::fs::write(state.store.images.join(&out), mp3)
        .await
        .map_err(|_| Missed::ForNow)?;
    let entry = json!({"id": id, "created": now() as i64, "kind": kind, "seconds": 0, "params": {"model": model, "recovered": true},
        "sources": [], "outputs": [out], "downloads": [], "duration": null, "device": {"music_session": sid, "device_id": to.id}});
    if state.store.add_history(entry).is_err() {
        crate::store::shred(&state.store.images.join(&out));
        return Err(Missed::ForNow);
    }
    state.store.mark_seen(&[sid.to_string()], false); // the session stays on the Tiiny until the entry is deleted
    Ok(json!({"id": id, "kind": kind}))
}

/// Delete the Tiiny's copy of these songs and loops (their entries are gone). Best effort, in the background (it waits
/// its turn for the device): never blocks or fails the local delete.
/// Each session goes to the Tiiny that made it (the entry's device id); an older entry without one goes to the active
/// one, and a Tiiny that is no longer saved can't be reached.
pub fn delete_device_sessions(state: &AppState, sessions: Vec<(String, Option<String>)>) {
    let current = state.settings.current();
    let jobs: Vec<(String, Target)> = sessions
        .into_iter()
        .filter(|(s, _)| !s.is_empty())
        .filter_map(|(s, dev)| {
            let to = match dev {
                Some(d) => state.settings.target_of(&d)?,
                None => current.clone(),
            };
            (!to.url.is_empty()).then_some((s, to))
        })
        .collect();
    if jobs.is_empty() {
        return;
    }
    let ids: Vec<String> = jobs.iter().map(|(s, _)| s.clone()).collect();
    state.store.mark_seen(&ids, false);
    let state = state.clone();
    tokio::spawn(async move {
        let _device = state.device_lock.lock().await;
        for (id, to) in jobs {
            let _ = device::call(
                &state,
                "DELETE",
                &format!("/v1/music/sessions/{}", quote(&id)),
                None,
                15,
                Some((&to.url, &to.key)),
            )
            .await;
        }
    });
}

/// The device sessions of these history entries: (session id, id of the Tiiny that made it, when recorded).
pub fn sessions_of(entries: &[Value]) -> Vec<(String, Option<String>)> {
    entries
        .iter()
        .filter_map(|e| {
            let s = e.pointer("/device/music_session")?.as_str()?;
            let d = e.pointer("/device/device_id").and_then(Value::as_str);
            Some((s.to_string(), d.map(String::from)))
        })
        .collect()
}
