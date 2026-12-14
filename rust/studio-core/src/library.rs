//! Jobs and the library: /api/jobs, history, /images/*, voices, saved chats, export, wipe, smart search.
//! Same routes and JSON as server.py.

use axum::{
    body::Bytes,
    extract::{DefaultBodyLimit, Path, State},
    http::{header, HeaderMap, StatusCode},
    response::{IntoResponse, Response},
    routing::{delete, get, post},
    Json, Router,
};
use serde_json::{json, Value};
use tokio::io::{AsyncReadExt, AsyncSeekExt};

use crate::routes::{error, mime, read_json, str_of, CHAT_BODY, MAX_BODY};
use crate::store::{safe_file, save_json, shred, word};

/// A write to the data folder failed (disk full, no permission): say so.
fn save_failed(e: &str) -> Response {
    error(
        StatusCode::INTERNAL_SERVER_ERROR,
        &format!("Couldn't save your changes: {e}"),
    )
}
use crate::{device, AppState};

pub fn routes() -> Router<AppState> {
    Router::new()
        .route(
            "/api/jobs",
            get(list_jobs)
                .post(submit_job)
                .layer(DefaultBodyLimit::max(MAX_BODY)),
        )
        .route("/api/jobs/{id}", get(one_job))
        .route("/api/jobs/{id}/cancel", post(cancel_job))
        .route("/api/history", get(history))
        .route("/api/device/recover", post(recover))
        .route("/api/history/delete", post(delete_entries))
        .route("/api/history/{id}", delete(delete_entry))
        .route("/api/history/{id}/fav", post(fav))
        .route("/images/{name}", get(image))
        .route(
            "/api/voices",
            get(voices)
                .post(save_voice)
                .layer(DefaultBodyLimit::max(MAX_BODY)),
        )
        .route("/api/voices/{id}", delete(delete_voice))
        .route("/api/chats", get(chats))
        .route(
            "/api/chats/{id}",
            get(chat)
                .post(save_chat)
                .layer(DefaultBodyLimit::max(CHAT_BODY)),
        )
        .route("/api/chats/{id}/delete", post(delete_chat))
        .route("/api/privacy/wipe", post(wipe))
        .route("/api/export", post(export))
        .route("/api/search", post(search))
}

fn not_found() -> Response {
    error(StatusCode::NOT_FOUND, "not found")
}

async fn list_jobs(State(state): State<AppState>) -> Json<Value> {
    Json(Value::Array(state.jobs.list()))
}

/// One job, polled fast while a chat reply streams in.
async fn one_job(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    match state.jobs.get(&id).filter(|_| word(&id)) {
        Some(j) => Json(j).into_response(),
        None => error(StatusCode::NOT_FOUND, "no such job"),
    }
}

async fn submit_job(State(state): State<AppState>, body: Bytes) -> Response {
    let mut req = match read_json(&body) {
        Ok(v) if v.is_object() => v,
        Ok(_) => return error(StatusCode::BAD_REQUEST, "expected a JSON object"),
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let obj = req.as_object_mut().unwrap();
    let kind = obj
        .remove("kind")
        .and_then(|k| k.as_str().map(String::from))
        .unwrap_or_default();
    if kind == "chat" {
        // the chat's speak tool uses a saved voice
        if let Some(vid) = obj.remove("voice_id").filter(device::truthy) {
            obj.insert(
                "voice".into(),
                state.store.voice_for(vid.as_str().unwrap_or("")),
            );
        }
    }
    match state.jobs.submit(&state, &kind, req) {
        Ok(v) => Json(v).into_response(),
        Err(e) => error(StatusCode::BAD_REQUEST, &e.0),
    }
}

async fn cancel_job(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    if !word(&id) || !state.jobs.cancel(&state, &id).await {
        return error(StatusCode::NOT_FOUND, "no such job");
    }
    Json(json!({"ok": true})).into_response()
}

async fn history(State(state): State<AppState>) -> Json<Value> {
    let _g = state.store.lock();
    Json(Value::Array(state.store.load_history()))
}

/// Save what the Tiiny holds that the gallery doesn't (clips and songs left by a restart or another studio).
async fn recover(State(state): State<AppState>, body: Bytes) -> Json<Value> {
    let check = read_json(&body)
        .ok()
        .and_then(|v| v.get("check").map(crate::device::truthy))
        .unwrap_or(false);
    Json(crate::media::recover::recover(&state, check).await)
}

/// The history entries with these ids, read before they are deleted (their Tiiny sessions go with them).
fn entries_of(state: &AppState, ids: &[String]) -> Vec<Value> {
    let _g = state.store.lock();
    state
        .store
        .load_history()
        .into_iter()
        .filter(|e| ids.iter().any(|i| i == str_of(e, "id")))
        .collect()
}

/// Drop the in-memory copies of deleted entries. A job that is still queued or running is stopped, not dropped: if it
/// stayed unknown to the table nothing could stop it, and its result would be saved after the delete.
async fn forget(state: &AppState, ids: &[String]) {
    for id in ids {
        if state.jobs.is_active(id) {
            state.jobs.cancel(state, id).await;
        } else {
            state.jobs.remove(id);
        }
        state
            .search_cache
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .remove(id);
    }
}

/// `Store::delete_entries` shreds files (zeros + fsync): not on the async runtime.
async fn delete_in_store(state: &AppState, ids: Vec<String>) -> Result<(), String> {
    let store = state.store.clone();
    tokio::task::spawn_blocking(move || store.delete_entries(&ids))
        .await
        .unwrap_or_else(|_| Err("the delete was interrupted".into()))
}

async fn delete_entries(State(state): State<AppState>, body: Bytes) -> Response {
    let req = match read_json(&body) {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let mut ids: Vec<String> = req
        .get("ids")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(|v| v.as_str().map(String::from))
        .collect();
    ids.sort();
    ids.dedup();
    let sessions = crate::media::recover::sessions_of(&entries_of(&state, &ids));
    let saved = delete_in_store(&state, ids.clone()).await;
    forget(&state, &ids).await;
    crate::media::recover::delete_device_sessions(&state, sessions); // the Tiiny's copy goes too
    if let Err(e) = saved {
        return save_failed(&e);
    }
    Json(json!({"ok": true, "deleted": ids.len()})).into_response()
}

async fn delete_entry(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    if !word(&id) {
        return not_found();
    }
    let ids = vec![id];
    let sessions = crate::media::recover::sessions_of(&entries_of(&state, &ids));
    let saved = delete_in_store(&state, ids.clone()).await;
    forget(&state, &ids).await; // the finished job's in-memory copy (prompt, label) goes too
    crate::media::recover::delete_device_sessions(&state, sessions);
    match saved {
        Ok(()) => Json(json!({"ok": true})).into_response(),
        Err(e) => save_failed(&e),
    }
}

async fn fav(State(state): State<AppState>, Path(id): Path<String>, body: Bytes) -> Response {
    if !word(&id) {
        return not_found();
    }
    let req = match read_json(&body) {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let fav = req.get("fav").map(device::truthy).unwrap_or(true);
    let saved = state.store.edit_history(&id, |e| {
        if fav {
            e.insert("fav".into(), json!(true));
        } else {
            e.remove("fav");
        }
    });
    match saved {
        Ok(()) => Json(json!({"ok": true, "fav": fav})).into_response(),
        Err(e) => save_failed(&e),
    }
}

async fn image(
    State(state): State<AppState>,
    Path(name): Path<String>,
    headers: HeaderMap,
) -> Response {
    if !safe_file(&name) {
        return not_found();
    }
    let path = state.store.images.join(&name);
    let Ok(mut file) = tokio::fs::File::open(&path).await else {
        return not_found();
    };
    let Ok(len) = file.metadata().await.map(|m| m.len()) else {
        return not_found();
    };
    let common = [
        (header::CONTENT_TYPE, mime(&name)),
        (header::CACHE_CONTROL, "no-store"),
        (header::ACCEPT_RANGES, "bytes"),
    ];
    // one byte range ("bytes=a-b", "bytes=a-", "bytes=-n"): a <video> asks for them to seek
    let range = headers
        .get(header::RANGE)
        .and_then(|v| v.to_str().ok())
        .and_then(|r| r.strip_prefix("bytes="))
        .and_then(|r| r.split_once('-'));
    let Some((a, z)) = range.filter(|(a, z)| {
        (!a.is_empty() || !z.is_empty()) && a.chars().chain(z.chars()).all(|c| c.is_ascii_digit())
    }) else {
        // not a range: the whole file
        let mut b = Vec::with_capacity(len as usize);
        return match file.read_to_end(&mut b).await {
            Ok(_) => (common, b).into_response(),
            Err(_) => not_found(),
        };
    };
    let last = len.saturating_sub(1);
    let (start, end) = if a.is_empty() {
        (len.saturating_sub(z.parse().unwrap_or(0)), last)
    } else {
        (
            a.parse().unwrap_or(u64::MAX),
            z.parse().unwrap_or(last).min(last),
        )
    };
    if len == 0 || start > end {
        return (
            StatusCode::RANGE_NOT_SATISFIABLE,
            [(header::CONTENT_RANGE, format!("bytes */{len}"))],
        )
            .into_response();
    }
    // seek and read just the asked bytes: a <video> seeks with many ranges
    let mut part = vec![0u8; (end - start + 1) as usize];
    if file.seek(std::io::SeekFrom::Start(start)).await.is_err()
        || file.read_exact(&mut part).await.is_err()
    {
        return not_found();
    }
    (
        StatusCode::PARTIAL_CONTENT,
        common,
        [(header::CONTENT_RANGE, format!("bytes {start}-{end}/{len}"))],
        part,
    )
        .into_response()
}

async fn voices(State(state): State<AppState>) -> Json<Value> {
    let _g = state.store.lock();
    Json(Value::Array(state.store.load_voices()))
}

/// The base64 payload of a data URI (media.py decode_uri).
pub(crate) fn decode_uri(uri: &str) -> Result<(String, Vec<u8>), String> {
    use base64::Engine;
    let bad = || "Expected a base64 data URI".to_string();
    let rest = uri.strip_prefix("data:").ok_or_else(bad)?;
    let (meta, data) = rest.split_once(";base64,").ok_or_else(bad)?;
    let ctype = meta
        .split(';')
        .next()
        .filter(|t| !t.is_empty())
        .unwrap_or("application/octet-stream")
        .to_string();
    let clean: String = data.chars().filter(|c| !c.is_whitespace()).collect();
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(clean)
        .map_err(|e| e.to_string())?;
    Ok((ctype, bytes))
}

async fn save_voice(State(state): State<AppState>, body: Bytes) -> Response {
    let req = match read_json(&body) {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let audio = match decode_uri(str_of(&req, "audio")) {
        Ok((_, a)) => a,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let vid = uuid::Uuid::new_v4().simple().to_string()[..10].to_string();
    let file = format!("voice-{vid}.wav");
    if let Err(e) = tokio::fs::write(state.store.images.join(&file), audio).await {
        return save_failed(&crate::store::io_reason(&e));
    }
    let name = Some(str_of(&req, "name").trim())
        .filter(|n| !n.is_empty())
        .unwrap_or("Voice")
        .chars()
        .take(60)
        .collect::<String>();
    let voice = json!({"id": vid, "name": name, "file": file, "text": str_of(&req, "text").trim(), "created": crate::jobs::now() as i64});
    let _g = state.store.lock();
    let mut voices = state.store.load_voices();
    voices.insert(0, voice.clone());
    if let Err(e) = state.store.save_voices(&voices) {
        shred(&state.store.images.join(&file)); // no entry would point at it
        return save_failed(&e);
    }
    Json(voice).into_response()
}

async fn delete_voice(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    if !word(&id) {
        return not_found();
    }
    let store = state.store.clone();
    // saved first, shredded after (and off the runtime, with the store lock let go): see Store::delete_entries
    let done = tokio::task::spawn_blocking(move || {
        let gone = {
            let _g = store.lock();
            let voices = store.load_voices();
            let (gone, keep): (Vec<Value>, Vec<Value>) =
                voices.into_iter().partition(|v| str_of(v, "id") == id);
            store.save_voices(&keep)?;
            gone
        };
        for v in gone {
            let f = str_of(&v, "file");
            if safe_file(f) {
                shred(&store.images.join(f));
            }
        }
        Ok::<(), String>(())
    })
    .await;
    match done {
        Ok(Ok(())) => Json(json!({"ok": true})).into_response(),
        Ok(Err(e)) => save_failed(&e),
        Err(_) => save_failed("the delete was interrupted"),
    }
}

async fn chats(State(state): State<AppState>) -> Json<Value> {
    Json(Value::Array(state.store.list_chats()))
}

async fn chat(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    if !word(&id) {
        return error(StatusCode::NOT_FOUND, "no such chat"); // before any file system access: the id is a URL segment
    }
    let path = state.store.chat_path(&id);
    match tokio::fs::read(&path).await.ok() {
        Some(b) => (
            [
                (header::CONTENT_TYPE, "application/json"),
                (header::CACHE_CONTROL, "no-cache"),
            ],
            b,
        )
            .into_response(),
        None => error(StatusCode::NOT_FOUND, "no such chat"),
    }
}

async fn save_chat(State(state): State<AppState>, Path(id): Path<String>, body: Bytes) -> Response {
    if !word(&id) {
        return not_found();
    }
    let mut convo = match read_json(&body) {
        Ok(v) if v.is_object() => v,
        _ => return error(StatusCode::BAD_REQUEST, "bad chat"),
    };
    convo["id"] = json!(id);
    convo["updated"] = json!(crate::jobs::now() as i64);
    if let Err(e) = save_json(&state.store.chat_path(&id), &convo) {
        return save_failed(&e);
    }
    Json(json!({"ok": true})).into_response()
}

/// Gone completely: the file is overwritten before removal.
async fn delete_chat(State(state): State<AppState>, Path(id): Path<String>) -> Response {
    if !word(&id) {
        return not_found();
    }
    let path = state.store.chat_path(&id);
    let _ = tokio::task::spawn_blocking(move || {
        if path.is_file() {
            shred(&path);
        }
    })
    .await;
    Json(json!({"ok": true})).into_response()
}

/// Delete every result, source, saved voice and chat (settings are kept).
async fn wipe(State(state): State<AppState>) -> Response {
    if state.jobs.any_active() {
        return error(
            StatusCode::CONFLICT,
            "Jobs are still running or queued; wipe after they finish.",
        );
    }
    // a wipe means gone whatever happens to the lists, so the shredding comes first here; it is slow (zeros + fsync
    // per file), so it runs off the async runtime
    let store = state.store.clone();
    let wiped = tokio::task::spawn_blocking(move || {
        let _g = store.lock();
        let sessions = crate::media::recover::sessions_of(&store.load_history());
        let files: Vec<_> = std::fs::read_dir(&store.images)
            .into_iter()
            .flatten()
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.is_file())
            .collect();
        for p in &files {
            shred(p);
        }
        let entries = store.load_history().len();
        let voices = store.load_voices().len();
        for e in std::fs::read_dir(&store.chats)
            .into_iter()
            .flatten()
            .flatten()
        {
            let p = e.path();
            if p.extension().and_then(|x| x.to_str()) == Some("json") {
                shred(&p);
            }
        }
        store.shred_leftovers();
        let saved = store.save_history(&[]).and_then(|_| store.save_voices(&[]));
        (sessions, entries, voices, files.len(), saved)
    })
    .await;
    let Ok((sessions, entries, voices, files, saved)) = wiped else {
        return save_failed("the wipe was interrupted");
    };
    state.jobs.clear();
    state
        .search_cache
        .lock()
        .unwrap_or_else(|e| e.into_inner())
        .clear();
    crate::media::recover::delete_device_sessions(&state, sessions);
    if let Err(e) = saved {
        return save_failed(&e);
    }
    Json(json!({"ok": true, "entries": entries, "voices": voices, "files": files})).into_response()
}

fn local_stamp(epoch: i64) -> String {
    jiff::Timestamp::from_second(epoch)
        .map(|t| {
            t.to_zoned(jiff::tz::TimeZone::system())
                .strftime("%Y%m%d-%H%M%S")
                .to_string()
        })
        .unwrap_or_default()
}

/// Zip the chosen results (files + an info.json of their settings), built in memory, never stored.
async fn export(State(state): State<AppState>, body: Bytes) -> Response {
    use std::io::Write;
    let req = match read_json(&body) {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let ids: Vec<&str> = req
        .get("ids")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect();
    let items: Vec<Value> = {
        let _g = state.store.lock();
        state
            .store
            .load_history()
            .into_iter()
            .filter(|e| ids.contains(&str_of(e, "id")))
            .collect()
    };
    let images = state.store.images.clone();
    // reading and compressing the files is blocking work: off the async runtime
    let zipped = tokio::task::spawn_blocking(move || {
        let mut buf = std::io::Cursor::new(Vec::new());
        let mut z = zip::ZipWriter::new(&mut buf);
        let opts = zip::write::SimpleFileOptions::default()
            .compression_method(zip::CompressionMethod::Deflated);
        for e in &items {
            let stamp = local_stamp(e.get("created").and_then(Value::as_f64).unwrap_or(0.0) as i64);
            let kind = e.get("kind").and_then(Value::as_str).unwrap_or("image");
            let outputs: Vec<String> = e
                .get("outputs")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .chain(
                    e.get("downloads")
                        .and_then(Value::as_array)
                        .into_iter()
                        .flatten(),
                )
                .filter_map(|v| v.as_str().map(String::from))
                .collect();
            for (n, f) in outputs.iter().enumerate() {
                let path = images.join(f);
                if !safe_file(f) {
                    continue;
                }
                if let Ok(data) = std::fs::read(&path) {
                    let suffix = std::path::Path::new(f)
                        .extension()
                        .map(|x| format!(".{}", x.to_string_lossy()))
                        .unwrap_or_default();
                    if z.start_file(
                        format!("{stamp}_{kind}_{}_{n}{suffix}", str_of(e, "id")),
                        opts,
                    )
                    .is_ok()
                    {
                        let _ = z.write_all(&data);
                    }
                }
            }
        }
        let info: Vec<Value> = items
            .iter()
            .map(|e| {
                let mut o = serde_json::Map::new();
                for k in [
                    "id", "kind", "mode", "created", "params", "text", "duration", "seconds",
                ] {
                    o.insert(k.into(), e.get(k).cloned().unwrap_or(Value::Null));
                }
                Value::Object(o)
            })
            .collect();
        if z.start_file("info.json", opts).is_ok() {
            let _ = z.write_all(
                serde_json::to_string_pretty(&info)
                    .unwrap_or_default()
                    .as_bytes(),
            );
        }
        let _ = z.finish();
        buf.into_inner()
    })
    .await;
    let Ok(zipped) = zipped else {
        return error(StatusCode::INTERNAL_SERVER_ERROR, "Couldn't build the zip");
    };
    let name = format!(
        "attachment; filename=\"tiiny-studio-{}.zip\"",
        local_stamp(crate::jobs::now() as i64)
    );
    (
        [
            (header::CONTENT_TYPE, "application/zip".to_string()),
            (header::CONTENT_DISPOSITION, name),
            (header::CACHE_CONTROL, "no-store".into()),
        ],
        zipped,
    )
        .into_response()
}

fn entry_text(e: &Value) -> String {
    let p = e.get("params").cloned().unwrap_or(json!({}));
    let parts = [
        p.get("prompt"),
        p.get("text"),
        p.get("caption"),
        p.get("lyrics"),
        e.get("text"),
    ];
    let words: Vec<String> = parts
        .into_iter()
        .flatten()
        .filter(|v| device::truthy(v))
        .map(|v| match v {
            Value::String(s) => s.clone(),
            other => other.to_string(),
        })
        .collect();
    words.join(" ").chars().take(2000).collect()
}

async fn embed(state: &AppState, model: &str, texts: &[String]) -> Result<Vec<Vec<f64>>, String> {
    let mut vecs = vec![];
    for chunk in texts.chunks(32) {
        let (code, res) = device::call(
            state,
            "POST",
            "/v1/embeddings",
            Some(json!({"model": model, "input": chunk})),
            120,
            None,
        )
        .await;
        if code != 200 {
            let msg = match res.get("error") {
                Some(Value::Object(e)) => e
                    .get("message")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                _ => res.to_string().chars().take(200).collect(),
            };
            return Err(msg);
        }
        let mut data: Vec<Value> = res
            .get("data")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        data.sort_by_key(|d| d.get("index").and_then(Value::as_i64).unwrap_or(0));
        for d in data {
            vecs.push(
                d.get("embedding")
                    .and_then(Value::as_array)
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_f64)
                    .collect(),
            );
        }
    }
    Ok(vecs)
}

/// Cache key text: the embedding model is part of it (another model's vectors live in a different space).
fn cache_key(model: &str, text: &str) -> String {
    format!("{model}\n{text}")
}

/// Rank saved results by meaning with the device's embedding model (vectors kept in memory only).
async fn search(State(state): State<AppState>, body: Bytes) -> Response {
    let req = match read_json(&body) {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_REQUEST, &e),
    };
    let query = str_of(&req, "query").trim().to_string();
    let (_, cat) = device::catalog(&state).await;
    let emb: Vec<Value> = cat
        .get("models")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter(|m| str_of(m, "type") == "Text Embedding")
        .cloned()
        .collect();
    let Some(model) = emb
        .iter()
        .find(|m| str_of(m, "status") == "running")
        .map(|m| str_of(m, "id").to_string())
    else {
        let need = emb
            .first()
            .map(|m| json!(str_of(m, "id")))
            .unwrap_or(Value::Null);
        return (StatusCode::CONFLICT, Json(json!({"error": {"message": "Smart search needs the embedding model loaded."}, "need_model": need}))).into_response();
    };
    let items: Vec<Value> = {
        let _g = state.store.lock();
        state
            .store
            .load_history()
            .into_iter()
            .filter(|e| !entry_text(e).is_empty())
            .collect()
    };
    let todo: Vec<&Value> = {
        let cache = state.search_cache.lock().unwrap_or_else(|e| e.into_inner());
        items
            .iter()
            .filter(|e| {
                cache.get(str_of(e, "id")).map(|c| &c.0) != Some(&cache_key(&model, &entry_text(e)))
            })
            .collect()
    };
    let texts: Vec<String> = todo.iter().map(|e| entry_text(e)).collect();
    let vecs = match embed(&state, &model, &texts).await {
        Ok(v) => v,
        Err(e) => return error(StatusCode::BAD_GATEWAY, &e),
    };
    {
        let mut cache = state.search_cache.lock().unwrap_or_else(|e| e.into_inner());
        for ((e, t), v) in todo.iter().zip(texts).zip(vecs) {
            if !v.is_empty() {
                // a row that came back without an embedding is asked for again next time
                cache.insert(str_of(e, "id").to_string(), (cache_key(&model, &t), v));
            }
        }
    }
    let q = match embed(&state, &model, &[query]).await {
        Ok(mut v) if !v.is_empty() => v.remove(0),
        Ok(_) => vec![],
        Err(e) => return error(StatusCode::BAD_GATEWAY, &e),
    };
    let norm = |v: &[f64]| {
        Some(v.iter().map(|x| x * x).sum::<f64>().sqrt())
            .filter(|n| *n != 0.0)
            .unwrap_or(1.0)
    };
    let qn = norm(&q);
    let cache = state.search_cache.lock().unwrap_or_else(|e| e.into_inner());
    let mut scored: Vec<(f64, String)> = items
        .iter()
        .filter_map(|e| {
            let id = str_of(e, "id");
            cache
                .get(id)
                .filter(|(_, v)| v.len() == q.len())
                .map(|(_, v)| {
                    (
                        q.iter().zip(v).map(|(a, b)| a * b).sum::<f64>() / (qn * norm(v)),
                        id.to_string(),
                    )
                })
        })
        .collect();
    scored.sort_by(|a, b| b.partial_cmp(a).unwrap_or(std::cmp::Ordering::Equal));
    let results: Vec<Value> = scored
        .into_iter()
        .map(|(s, i)| json!({"id": i, "score": (s * 10000.0).round() / 10000.0}))
        .collect();
    Json(json!({"results": results})).into_response()
}

#[cfg(test)]
mod stamp_tests {
    #[test]
    fn local_stamp_is_date_dash_time() {
        // YYYYMMDD-HHMMSS in local time (export file names)
        let s = super::local_stamp(1_700_000_000);
        assert_eq!(s.len(), 15, "{s}");
        assert!(
            s.chars()
                .enumerate()
                .all(|(i, c)| if i == 8 { c == '-' } else { c.is_ascii_digit() }),
            "{s}"
        );
        assert!(s.starts_with("2023111"), "{s}"); // 2023-11-14 or -15 depending on the zone
    }

    #[test]
    fn dated_names_start_with_the_local_date_and_time() {
        // YYYY-MM-DD_HHMM_name (gallery file names)
        let n = crate::media::dated("x.png");
        let (stamp, rest) = n.split_at(15);
        assert_eq!(rest, "_x.png", "{n}");
        let b = stamp.as_bytes();
        assert!(b[4] == b'-' && b[7] == b'-' && b[10] == b'_', "{n}");
        assert!(
            stamp.chars().filter(|c| c.is_ascii_digit()).count() == 12,
            "{n}"
        );
    }
}
