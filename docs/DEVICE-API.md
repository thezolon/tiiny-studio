# Tiiny device API reference

Everything the Tiiny Pocket answers on the network, in one place. Collected from 2026-10-25 against
**TiinyOS 0.1.35** (device system API 0.1.0, knowledge base 2.0.0) and kept current through **0.1.38**; an entry
that changed or was added later names the version it was tested on. **Rechecked 2026-11-29 on TiinyOS 0.1.60**
(desktop app 1.1.0), a big change: read "TiinyOS 0.1.60" under Known quirks first. Four sources, marked per endpoint:

| mark | meaning |
|---|---|
| **tested** | called and checked by Tiiny Studio or while building it |
| **spec** | in an OpenAPI spec the device or the PC Service publishes (exact paths and schemas) |
| **docs** | in Tiiny's developer docs (dev.tiiny.ai), with example requests |
| **app** | only seen in the TiinyOS desktop app's code; behaviour not checked |

After a TiinyOS update, run `python tools/api_snapshot.py` (or `--check` to only compare): it refetches
the specs, lists every added/removed/changed endpoint, regenerates [api/kb.md](api/kb.md) and, since 0.1.60,
[api/box.md](api/box.md) (the device's routes, from the TiinyOS PC Service on this computer; the app must be running),
prints the TiinyOS version and probes the read-only routes below. [api/gateway.md](api/gateway.md) is the 0.1.39 list:
the device stopped serving that spec in 0.1.60.

## Services and ports

| port | service | reachable over | notes |
|---|---|---|---|
| **80** | gateway: routes to everything below | Wi-Fi/LAN and USB | the only port you normally need |
| 80 `/api/v1/sys`, `/api/v1/account`, `/api/v1/apps`, `/api/v1/webapp`, `/api/v1/chat/history` | system & account service (FastAPI) | " | up to 0.1.39 **spec**: `/openapi.json`, `/docs` → [api/gateway.md](api/gateway.md) (the 0.1.39 list). **0.1.60: `/openapi.json`, `/docs`, `/redoc` 404**; of `/api/v1/sys` only `device_info`, `storage`, `ac_power/` still answer |
| 80 `/services/<backend>/…` | **new in 0.1.60**: one prefix per backend: `model`, `kb`, `chat-history`, `hardware-upgrade`, `wifi`, `tts`, `connector`, `agent-services`, `auth`, `title-model`, `backup`, `presenton` | " | **spec** (PC Service `/docs/box-openapi`, 348 paths); GETs **tested** 2026-11-29: the same answer as the old route where one exists (`/services/model/api/v1/models/running` = `/api/v1/models/running`). `presenton` answers 404 when its app isn't running |
| 80 `/upgrade/api/v2/…` (= `/services/hardware-upgrade/api/v2/…`) | **new in 0.1.60**: upgrade service v2: device state and version, power, update jobs, metrics | " | **spec** (`/docs/box-openapi`); GETs **tested** (see System and power) |
| 80 `/api/v1/models`, `/api/v1/npu`, `/v1/*`, `/api/tags`, `/api/chat` | model service (also on 8800 on the device) | " | no published spec; documented below |
| 80 `/kb/*` | knowledge base / vault ("SimpleMem") | " | **spec**: `/kb/openapi.json`, `/kb/docs` → [api/kb.md](api/kb.md) |
| 80 `/v1/config`, `/v1/<connector>/…`, `/v1/mcp/…` | on-device assistant: connectors and MCP | " | **docs** |
| 80 `/api/services` | app services (Tiiny App Farm) | " | **docs**/**app** |
| dynamic | each loaded model's own container | Wi-Fi/LAN only | port from `GET /api/v1/models/running`; no auth |
| 8800 | model service directly | on the device only | the docs use `:8800`; not reachable from the network |
| 5555 | upgrade/OTA service | on the device only | `/api/upgrade/*`; since 0.1.60 its v2 API is reachable through port 80 (`/upgrade/api/v2/…`) |
| 60000 on the **PC** | TiinyOS PC Service (`http://127.0.0.1:60000`, desktop app 1.1.0) | the PC running TiinyOS | **new in 0.1.60**: forwards the same routes to the Tiiny with the same key (**tested**: every GET checked gave the same status on both). Its own extras: `/version`, `/status`, `/devices_list`, `/account/auth_keys`, `/file_bridge/*`, `/health`; Swagger at `/docs`, specs at `/docs/openapi` (375 paths) and `/docs/box-openapi` (348, the device's external routes) |
| 39218 | discovery metadata `GET /device.json` | Wi-Fi/LAN | no auth; names, addresses, USB link details |
| 39217/udp | discovery broadcast (`GADGET_DISCOVER_V1`) | LAN | `_gadget._tcp` mDNS/DNS-SD too |
| 9109 | community NPU dashboard + `/metrics` (optional, not part of TiinyOS) | Wi-Fi/LAN | only if installed on the device |
| 3588 | open on the USB link only | USB | purpose unknown; not listed in device.json |

**Interactive docs (0.1.60):** the device's own `/docs`, `/redoc` and `/openapi.json` answer 404; `/kb/docs` and
`/kb/openapi.json` still work. The full route lists now come from the PC Service: `/docs/openapi` and
`/docs/box-openapi` on `127.0.0.1:60000`. `box-openapi` leaves out the model service (`/api/v1/models/*`, `/v1/*`,
the Ollama routes): those still have no spec anywhere. **Up to 0.1.39:** only two services published them: `/docs` and `/redoc` (system & account) and
`/kb/docs`, `/kb/redoc` (vault). Models/inference, the assistant's connectors and `/api/services` have no
docs or spec (`/v1/docs` 404); model containers vary (Foundation-1 has `/openapi.json`, the llama.cpp chat
container doesn't). The pages need the API key for "Try it out" calls.

**Auth:** `Authorization: Bearer <API key>` on port 80 (the key TiinyOS shows; the device accepts more
than one). The Anthropic-style route also accepts `x-api-key` (**tested**); no key → 401. Discovery (39218) and model containers
need no key (**re-tested** 0.1.60: no key → 401 on port 80 and on the PC Service). **Until the TiinyOS desktop app connects after the device boots, port 80 answers 502 on
every route** (TiinyOS "Auto Start" avoids this).

**Host names** (TiinyOS maps them to the device): `openai.api.tiiny`, `anthropic.api.tiiny`,
`ollama.api.tiiny`, `api.tiiny`. All of them are the same port 80 — the routes below work on the plain IP
too (**tested**).

## System and power

| method | path | what | mark |
|---|---|---|---|
| POST | `/upgrade/api/v2/device/shutdown`, `/upgrade/api/v2/device/reboot` | **0.1.60 power off / restart** (no body; `202`, or `503` while not allowed). Offered when `GET /upgrade/api/v2/device` lists it in `data.allowed_actions` (`download`, `install`, `clear_cache`, `switch_env`, `reboot`, `shutdown` on 2026-11-29). Not called yet: the routes exist (GET → 405) | **spec** |
| GET | `/upgrade/api/v2/device` | **0.1.60: the TiinyOS version** (`data.versions.current`, e.g. `"0.1.60"`), `activity.status` (idle…), `health.status`, `network.status`, `reboot_pending`, `allowed_actions`, `backend_connectivity` (can it reach the update server) | **tested** (0.1.60) |
| GET | `/upgrade/api/v2/metrics`, `/health`, `/versions`, `/jobs`, `/jobs/current`, `/history` | system load (`data.system.cpu_percent`, `memory_total_bytes`, `memory_available_bytes`, `load_average`); the service's own version; available versions; update jobs | **tested** (0.1.60) |
| GET | `/services/hardware-upgrade/status` | `data.current_version`, `available_version`, `update_available`, `upgrade_process` (status, step, target) | **tested** (0.1.60) |
| POST | `/api/v1/sys/shutdown/` | **removed in 0.1.60** (404; use the v2 route above). Up to 0.1.39: power off (empty body). Replies `{"status":"ok","message":"System shutdown will be initiated in seconds via D-Bus"}` (0.1.36 and earlier: `…via host API`); off within ~10 s. **Broken in TiinyOS 0.1.36** (same reply, the device stays on); **fixed in 0.1.37** (tested over USB and Wi-Fi, 2026-10-29) | **tested** |
| POST | `/api/v1/sys/reboot/` | **removed in 0.1.60** (404; use the v2 route above). Up to 0.1.39: restart (empty body) → `{"status":"ok","message":"System reboot will be initiated in seconds via D-Bus"}`; the device reboots (uptime resets) and is back in ~1 min, then port 80 is 502 until `tiiny login` (Known quirks). Tested 2026-11-28, 0.1.39 | **tested** |
| GET / POST | `/api/v1/sys/ac_power/` | power on automatically when plugged in: GET → `{"status","ac_power": bool}`; POST `{"switch": 0\|1}` | **tested** (GET), **app** (POST) |
| GET | `/api/v1/sys/status` | **removed in 0.1.60** (404 on the device and the PC Service). Replacements: CPU and memory in `/api/v1/npu/status` (`cpu.total_percent`, `memory.usage_percent`) or `/upgrade/api/v2/metrics`; disk in `/api/v1/sys/storage`; no GPU figure any more. Up to 0.1.39: live `cpu`, `memory`, `gpu`, `npus`, `disk`; `disk` = `{total_bytes, used_bytes}` | **tested** |
| GET | `/api/v1/sys/performance` | **removed in 0.1.60** (404). Up to 0.1.39: request timings per endpoint: `summary`, `endpoints` (`limit`, `sort_by`, `include_stats_endpoint`) | **tested** |
| GET | `/api/v1/sys/device_info` | cpu, gpu, dnpu, ram, storage, network. **0.1.60:** no version, device name or settings any more (`tiiny_os`, `version`, `device_name`, `setting` gone; `sn`, `sku_number` new; `device_model_name` "Tiiny Pocket"): get the version from `/upgrade/api/v2/device` | **tested** (0.1.60) |
| POST | `/api/v1/sys/setting` | change a device setting | **spec** |
| POST | `/api/v1/sys/base_urls` | runtime base URLs | **spec** |
| GET | `/api/v1/sys/storage` (tested, see Models), `/storage/llm` (`{total_size, models: []}` on 0.1.39; **404 in 0.1.60**), `/storage/agent` | storage use | **tested** / **spec** |
| DELETE | `/api/v1/sys/storage/agent/{agent_name}` | delete an agent's data | **spec** |
| GET/POST | `/api/v1/sys/wifi/wifi_list`, `wifi_connect`, `wifi_disconnect`, `connection_status`, `connection_switch`, `wifi_change`, `wifi_auto_connect` | Wi-Fi setup | **docs**/**app** — 404 on port 80 over Wi-Fi (2026-10-25); probably USB/first-setup only. **0.1.60:** under `/services/wifi/api/v1/sys/wifi/…` (`wifi_list` 200 **tested**, the rest **spec**) and `/services/wifi/api/v1/sys/network` (`interfaces`, `status`; **tested**) |
| GET | `/api/v1/npu/status` | NPU memory budget and utilisation (util only while a model is loaded). **0.1.60:** `hm_smi_available`, `devices[]` (empty with nothing loaded), `cpu.total_percent`, `memory.usage_percent`, `occupants[]`, `npu.status` ("ready"). **`occupants` = the requests in progress** (what the Tiiny CLI's `tiiny tasks ls` shows): one entry per app (`app_id`, e.g. `"API"`), each with `activate_model[]` (`model_name`, `port`, `active_request_count`, `active_tasks[]`: `task_type`, `modality` e.g. `"chat"`, `started_at`); `[]` when idle (tested 2026-11-29 during one chat request, tiiny-api-notes `tools/tasks_check.py`) | **tested** (0.1.60) |
| GET | `/api/v1/tasks` | **doesn't exist**: 404 on 0.1.60 on port 80 and the PC Service, as do `/api/v2/tasks`, `/v1/tasks`, `/services/model/api/v1/tasks` and `/v2/tasks`, `/upgrade/api/v2/tasks`. Requests in progress: `occupants` above. OTA update jobs: `GET /upgrade/api/v2/jobs`, `/jobs/current` | **tested** (0.1.60) |
| GET | `:39218/device.json` | discovery: device name, IPv4/IPv6, USB network (`usb.network`, `device_ip`, `host_ip`), metadata URLs | **tested** |
| POST | `:5555/api/upgrade/check`, `download_and_ota_prepare?target_version=`, `upgrade_to?target_version=prepared`, `pause_prepare`, `resume_prepare`, `reboot`; GET `status`, `status/v2` | firmware updates | **docs**/**app** (on-device only) |

## Models

All through port 80 (the model service). `{id}` is the URL-encoded model id, e.g. `Qwen%2FQwen-Image-2.1`.

| method | path | what | mark |
|---|---|---|---|
| GET | `/api/v1/models/?including_downloading=false` | installed models: `id`, `status` (running/stopped…), `type`, `input`, `supported` (e.g. `Image Editing`, `Tool Use`), `npu_usage` (% of NPU), `load_time`, `desc` | **tested** |
| GET | `/api/v1/models/running` | top-level `running`/`pending` are lists of model-id **strings**; `instances.running[]` has the detail per instance: `instance_id`, `model_id`, `port`, `status`, `progress`, `npu_usage`, `last_inference_time`. **Readiness gotcha:** an id shows in `running` while it is still loading — inference (incl. `/api/generate`) answers `"<id>" is not loaded` until that instance reads `status: running` **and** `progress: 100.0`, so poll the instance, not the string list (tested 2026-11-28, 0.1.39; the response shape is the same on 0.1.60, the gotcha not rechecked) | **tested** |
| GET | `/api/v1/models/{id}/unload_candidate` | does it fit? `unload_required`, `model_id[]` to unload, `npu_required/available` | **tested** |
| POST | `/api/v1/models/{id}/launch` `{"model_id": id}` | load (async; poll `running`) | **tested** |
| POST | `/api/v1/models/{id}/launch/stream` | load with progress stream | **app** |
| POST | `/api/v1/models/{id}/stop` | unload | **tested** |
| POST | `/api/v1/models/unload_all` | unload everything | **tested** |
| GET | `/api/v1/models/?including_downloading=true` | the same plus models being downloaded: `status` downloading → downloaded, or `error` (e.g. no internet), `progress` 0-100, `need_update`. A loaded model reads `running`; one being loaded into memory reads `loading` with the load's `progress` (and is `pending` in `/models/running`) until it is `running` (tested 2026-11-22) | **tested** |
| POST | `/api/v1/models/{id}/download` (empty body) | start a download: `{"message": "start download …", "progress": 0.0}`; watch it with the list above. The id keeps its `/` here. The Tiiny downloads over its own Wi-Fi. With its Wi-Fi off (on USB) it still answers 200 "start download …", but the row turns `status: error` at `progress: 0` at once and stays there; every `need_update` reads false; `DELETE` of that row answers "deleted finish." and it is gone (**tested** 2026-11-22) | **tested** (0.1.39) |
| POST | `/api/v1/models/{id}/pause_download` (empty body) | pause a download: `{"message": "… download paused successfully.", "status": "download_stop", "progress": 28.06, …}`; the list shows `status: download_stop`. A second pause is no error: 200 `{"message": "Model … is not currently downloading.", "status": "download_stop", …}`. **Resume** = `POST …/download` again: it continues from where it stopped (the progress may drop a little) | **tested** (0.1.39, 2026-11-21 and 22) |
| POST | `/api/v1/models/{id}/interrupt`; `/api/v1/models/interrupt_all` | **not a download cancel**: only stops an in-flight chat reply (`"No in-flight chat completion found"`); a download keeps going. To cancel one, pause it and `DELETE` it (the studio does): `DELETE` of a paused download answers `deleted finish.` and the row is gone at once (**tested** 2026-11-21); so does `DELETE` of one that is still downloading (not paused first: 200, gone at once and stays gone, **tested** 2026-11-22) | **tested** (0.1.39) |
| GET | `/api/v1/models/storage` | disk use per model: `data.models[]` with `model_id`, `size_bytes`, `docker_*_size`; totals (`total_size_bytes`, shared/unique) | **tested** (0.1.39) |
| GET | `/api/v1/sys/storage` | `{status, data, warns}`: `data.total_bytes`, `data.used_bytes`, `data.remaining_bytes`, `data.details[]` (`name`, `size_bytes`); the studio reads its free space here. Up to 0.1.39 the same totals were also in `GET /api/v1/sys/status` under `disk` (gone in 0.1.60) | **tested** (0.1.60) |
| DELETE | `/api/v1/models/{id}` | delete a downloaded model: `{"message": "Model … deleted finish."}`; the id keeps its `/`. What the device does with a model that is loaded is **not verified** (the fake refuses it with 409: a guess) | **tested** (0.1.39) |
| GET | `/api/v1/models/online_models` | the Model Store: a bare list, keyed by `model_id`; `name`, `type`, `params`, `npu_usage`, `desc`, `supported`, `context_window`, `recommend_rank`, `status` (`downloaded`/`not_downloaded`), `progress`, `need_update`, `version_label`; `tags[]`: `size` (bytes, the download), `version`, `update_title`, `update_desc` | **tested** |
| POST | `/api/v1/models/import`, `/import/inspect`; GET `/import/toolkits` | import a custom model (checks toolkit support) | **docs**/**app** |
| GET | `/api/v1/models/types`, `/api/v1/model-stats` | model types, stats | probed |

**Updating a model = delete + download** (tested on 0.1.39): there is no update call. `need_update` in the model list
says one is waiting. Two traps: while the Tiiny has no internet every model reads `need_update: false` (so "no
updates" can just mean it's offline), and the store's `version_label` is not the build a download installs, so don't
compare versions. A download that fails after the delete leaves the model missing until it is downloaded again.
| GET (ws) | `/api/v1/models/running/ws`, `/api/v1/models/npu/status/ws` | live updates | **app** |
| GET | `/api/v1/statistics/week_usage?start_date=…`, `/app_week_usage` | usage stats | **app** (needs `start_date`) |

## Inference: OpenAI-compatible (`/v1`)

The **device handles one request at a time**; parallel requests to different models slow each other down badly.

**A model has to be loaded to answer** (tested 2026-11-22, 0.1.39). A request that names an installed model which isn't loaded (chat, speech, embeddings, images) answers 404 `{"error": {"message": "\"<id>\" is not loaded.", "type": "model_not_found", "code": 404}}`; with model `default` (or none) and no suitable model running, 503 `{"error": {"message": "No suitable model is currently running.", "type": "service_unavailable"}}`; `/v1/ocr` with nothing running gives the same 503. Nothing loads a model on demand, so load first (the studio does). The fake Tiiny in `testdata/fake_tiiny.py` answers the same, for chat, images, speech, transcriptions, OCR and embeddings.

| method | path | what | mark |
|---|---|---|---|
| GET | `/v1/models` | loaded models; each has `aliases` (`default` = the loaded chat model), `supports_vision`, `supports_chat`, `thinking`, `context_window` | **tested** |
| POST | `/v1/chat/completions` | OpenAI chat. Streaming (`reasoning_content` deltas when thinking), tools/tool calls, images as `image_url` data URIs. Thinking off: `chat_template_kwargs: {"enable_thinking": false}` (gpt-oss rejects it; use `reasoning_effort`). Model `default` = whatever is loaded | **tested** |
| GET | `/v1/capabilities?model=<id>` | what a loaded **chat or voice** model can do (0.1.38). Chat: `thinking` {`supported`, `toggleable`, `enabled_by_default`, `levels`, `default_level`}, vision, `input_modalities`, `supported`. Voice: `support_voice_clone`, `support_custom_voice` (built-in `supported_speakers`), `support_voice_design`, `support_instruct`, `support_speed`, `supported_languages`, `sample_rate`. Other models answer 400 "does not support tts"; a model that isn't loaded, 503. Music: `/v1/music/info?model=` (`config_schema`, `default_config`, per-task `defaults`); 3D: `/v1/3d/capabilities?model=`. Image, OCR and ASR models have no such route (catalog row and `desc` only) | **tested** |
| POST | `/v1/embeddings` | embeddings (load an embedding model, e.g. Qwen3-Embedding-0.6B) | **tested** |
| POST | `/v1/rerank` | `{model, query, documents[]}` (not in the OpenAI spec) | **docs** |
| POST | `/v1/images/generations` | create: `model, prompt, size "WxH", negative_prompt, seed, steps, guidance_scale, response_format`; **edit**: add `image` (one, base64/data URI) or `images` (array, up to 10) with an edit-capable model. `n` > 1 fails: one image per request. `/images/edits` and `/variations` don't exist | **tested** |
| POST | `/v1/image/generate/stream` | image generation with progress | **app** |
| POST | `/v1/audio/speech` | voice clone: `model, input, ref_audio` (base64 WAV), `ref_text` (both required), `language, instruct, response_format wav\|pcm\|mp3`. The Base model only clones | **tested** |
| POST | `/v1/audio/transcriptions` | multipart `model, file, language`; json/text only. Resample 48 kHz stereo to 16 kHz mono first | **tested** |
| POST | `/v1/ocr?model=<id>` | `{"input": data URI, "response_format": "json"}` → `data[0].text` + lines. PP-OCRv6 works. GLM-OCR: since 0.1.60 `/v1/ocr` answers 400 "does not support /v1/ocr. Use /v1/chat/completions with an image." and the gateway's chat route reads it on every link (USB too; tested 0.1.62, ~2 s); up to 0.1.39 `/v1/ocr` answered 404 "Endpoint not found", gateway chat refused it and only its own port worked (Wi-Fi) | **tested** |
| GET/POST | `/v1/music/info`, `/v1/music/sessions`, `/v1/music/generate[/wav\|/preview\|/resume]`, `/v1/music/sessions/{id}/download?format=mp3` | music (Foundation-1 loops via `/generate/wav` with `{model, prompt, config}`; SongGeneration via `/generate/preview` + `/resume`) | **tested** |
| GET/POST | `/v1/3d/capabilities`, `/v1/3d/tasks`, `/v1/3d/tasks/{id}`, `/v1/3d/tasks/{id}/cancel` | 3D models' stages: multipart `stage` (background, shape, simplify, texture, export), `params` JSON, files. Each model lists its stages, inputs and params at `/v1/3d/capabilities` (`api_schema: image-to-3d/v2`); see the 3D notes below | **tested** (Hunyuan3D-2.1, TRELLIS.2-4B) |
| GET | `/v1/video/info?model=<id>` | a loaded video model's options (0.1.38): `canvases` (the only sizes it takes: MiniMax-H3-Turbo 1344x768, 768x1344, 832x480, 480x832), `step_options` (4-8), `default_steps` (7), `fps` (24), `max_keyframes` (2), `audio` (32 kHz stereo). The 2026-12 package (0.1.62) adds 1024x768, 768x1024, 768x768, 640x480, 480x640 and 480x480, has only 4 steps, and lists the lengths it renders as `frames` `{default, min, max, step}`, overall and per canvas: 124-362 in steps of 17 at 768p, 124-192 at 480p. `/v1/video/capabilities` doesn't exist | **tested** |
| POST/GET/DELETE | `/v1/videos`, `/v1/videos/{id}`, `/v1/videos/{id}/content` | OpenAI-style video jobs (0.1.38). POST `{model, prompt, size "WxH", seconds "2", steps, seed, image}` (a start frame as a data URI; `last_image` (and the other names tried) is ignored on 0.1.38: the clip ends on the prompt's scene) queues a clip and answers `{id, status: queued}`; only an empty `prompt` is refused there, anything else (a size the model wasn't made for) fails the clip a few seconds later with `error.message`. Poll `GET /v1/videos/{id}` (`status` queued → in_progress → completed/failed, `progress` 0-100, `frames`, `fps`; the length is rounded up to whole latent frames, 2 s → 56 frames). `GET …/content` is the MP4 (H.264 + AAC). **DELETE** removes it and also stops a render (there's no `/cancel`); otherwise clips stay listed at `GET /v1/videos` for an hour. Took 435 s for 2 s at 832x480 with 4 steps, over 15 min with 7, 1916 s (32 min) for 5 s at 1344x768 with 4 steps, and 737 s for 7 s at 832x480 with 4 steps. **Maximum length 7 s** at both sizes: 8 s and longer fail at once with "no exported bucket fits a request needing [audio=…, target_video=…]" (the submit accepts any length). **The 2026-12 package takes frame counts instead** (0.1.62, see Known quirks): POST an integer `frames` from `/v1/video/info`, and `codec` `h264`, `vp9` or `av1` (its default). **A render may take at most 1 hour** (see Known quirks: a timed-out render keeps the NPU busy) | **tested** (MiniMax-H3-Turbo) |

## Inference: Anthropic- and Ollama-compatible

| method | path | what | mark |
|---|---|---|---|
| POST | `/v1/messages` | Anthropic Messages API (on `anthropic.api.tiiny` or the IP) | **docs** |
| GET | `/v1/models` | model list in Anthropic format | probed |
| POST | `/api/chat` | Ollama chat | **docs** |
| GET | `/api/tags` | Ollama model list (all installed models) | **tested** |
| POST | `/api/generate` | Ollama generate (`{model, prompt, stream:false, options:{num_predict,…}}`, `think:false` to skip reasoning). Reply carries timing: `eval_count` + `eval_duration` (ns) = decode tokens and time, so `eval_count/eval_duration` = decode tok/s, plus `prompt_eval_count`/`prompt_eval_duration` and `total_duration` — the clean way to benchmark a model's decode speed (and from it, effective NPU memory bandwidth = model bytes × tok/s) | **tested** (0.1.39) |
| GET | `/api/ps` | Ollama "running models": `name`, `size` (bytes), `context_length`, `expires_at` | **tested** (0.1.39; answers 200 on 0.1.60) |

## Model containers (direct, Wi-Fi/LAN only, no auth)

Port from `GET /api/v1/models/running`; changes on every load. Blocked over USB.

| model | call |
|---|---|
| Qwen3-TTS (Base) | `POST :port/v1/synthesize {"text", "config": {"ref_audio", "ref_text", "language", "instruct"}}` → `audio_data` (24 kHz WAV) |
| Foundation-1 | `POST :port/v1/generate/wav {"prompt", "config": {seconds_total, steps, cfg_scale, seed}}` → WAV; has `/openapi.json` |
| SongGeneration-v2 | `POST :port/v1/generate {"config": {caption, lyrics, generation_type: mixed\|bgm\|vocal\|separate, seconds_total, seed, steps, temperature, top_k, top_p}}` → `audio_data` (48 kHz); only `config` at the top level |
| Hunyuan3D-2.1 | `POST :port/v1/tasks` (multipart, as `/v1/3d/tasks`); `GET :port/v1/tasks/{id}` |
| GLM-OCR | `POST /v1/chat/completions` (gateway, 0.1.60+; its own port `:port` up to 0.1.39) with the image and the text `Text Recognition:` |

## Knowledge base / vault (`/kb`)

Full list (54 endpoints, from the device's own spec): [api/kb.md](api/kb.md). The vault service calls
itself "SimpleMem Knowledge Base Service" 2.0.0.

**Before you start:** files are only indexed while an **embedding model** is loaded (e.g.
`Qwen/Qwen3-Embedding-0.6B`, ~1% NPU), and a normal search (and the nightly summaries) want a **chat
model** loaded too; without one TiinyOS shows "model not loaded" alerts and searches stall.
`fast_mode: true` skips the chat model. The docs send `Host: kb.tiiny.local`; it isn't needed on the IP.
Same `Authorization: Bearer <API key>` as everything else.

### Files: upload → index → search → rename → download → delete (**tested** 2026-10-25)

| step | call | body | real response (trimmed) |
|---|---|---|---|
| upload | `POST /kb/upload` | multipart `file` (optional `finalize_now`, `source_id`, `timestamp`) | `{"success": true, "source_id": "file-8cb17251b7f4", "filename": "…", "chunks": 1, "vectorized": false, "finalized": false}` (0.1 s) |
| list | `GET /kb/sources?limit=500` | — | `{"count", "total", "limit", "offset", "items": [{"source_id", "filename", "source_type", "chunk_count", "finalized", "vectorize_status", "dream_status", …}]}` |
| index | `POST /kb/finalize` | `{"source_id": "file-…"}` | `{"success": true, "generated_entries": 1}` (0.9 s) |
| search | `POST /kb/retrieve` | `{"question": "…", "fast_mode": false, "include_memory_context": false}` | `{"success", "query", "count", "results": [{"entry_id", "lossless_restatement": "Source file: …\n\n<text>", "keywords", …}]}` (26 s with no chat model loaded) |
| rename | `PATCH /kb/sources/{source_id}` | `{"filename": "new name.txt"}` | `{"success": true, "item": {…}}` |
| download | `GET /kb/files/{source_id}` | — | the original file, byte for byte |
| delete | `POST /kb/delete-memory` | `{"source_id": "file-…"}` | `{"success": true, "deleted_entries": 1, "removed_chunks": 1, "deleted_source": true}`; gone from search too |

`include_memory_context` defaults to **true**: the search then also pulls in your personal memory
(profile, facts). Set it to false to search only files. `GET /kb/retrieve?question=…` works too, and
`POST /kb/query` takes the same body.

```bash
KEY=your-api-key; TIINY=http://192.168.1.50
curl -H "Authorization: Bearer $KEY" -F "file=@notes.txt" $TIINY/kb/upload
curl -H "Authorization: Bearer $KEY" "$TIINY/kb/sources?limit=500"
curl -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{"source_id":"file-…"}' $TIINY/kb/finalize
curl -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{"question":"…","include_memory_context":false}' $TIINY/kb/retrieve
```

### Conversations, daily summaries and memory (**spec**; read-only parts checked)

TiinyOS chats are stored in the vault as conversations and summarised ("dreamed") into memory entries
by a background worker, nightly 23:00–05:00 by default. All of it can be read and managed:

| method | path | what |
|---|---|---|
| POST | `/kb/upload_conversation` | add conversation text: `text`*, `time`* (`/stats` for counts) |
| POST | `/kb/add` | add a single memory: `speaker`*, `content`*, `timestamp`, `source_id`, `auto_finalize` |
| POST | `/kb/finalize_conversation` | summarise pending conversation text now |
| GET | `/kb/sources/conversations`, `/kb/sources/files` | conversation sources / file sources only |
| GET / DELETE | `/kb/conversation_days`, `/kb/conversation_days/{day}` | stored conversations per day |
| GET / PUT | `/kb/memory/schedule` | the nightly window (`nightly_start_hour`* …); GET also shows the summary worker's state (**tested**) |
| GET / PUT | `/kb/memory/model` | which model writes the summaries (`model_id`); GET → `{"model_id": "", "automatic_summary_enabled": true, "running_models": []}` (**tested**) |
| POST | `/kb/memory/process` | run memory processing now |
| GET / POST / PATCH / DELETE | `/kb/memory/facts`, `/kb/memory/facts/{fact_id}` | extracted facts (`fact_type`, `subject`, `predicate`, `object`, …), filterable (`status`, `fact_type`, `subject`, `q`) |
| GET / POST | `/kb/memory/proposals`, `/{id}/approve`, `/{id}/reject` | facts waiting for approval |
| POST | `/kb/context` | build the memory context the assistant uses: `query`*, `include_user_context`, `include_facts`, `include_vector_memories`, `max_tokens` |
| GET / PATCH | `/kb/user-context`, `/kb/user-context/profile/{field}`, `/kb/user-context/versions?limit=1` | your profile (occupation, preferences, more_about_you) |

**How the memory pipeline behaves** (read from the spec and the live data shapes, 2026-10-25; not
stress-tested):
- **Writers:** anything with the API key — files (`/kb/upload`), single memories with a free-form
  `speaker` (`/kb/add`), conversation text (`/kb/upload_conversation`, which TiinyOS chats feed as
  "conversation days"). There's no per-agent permission model in the API.
- **"Dreaming":** every source has `dream_status`, `dream_attempt_count`, `dream_deferred_until`;
  conversation days have `has_summary`, `summary_memory_worthy`, `summary_consumed`,
  `summary_refinement_status` (`queued`/`success`/`skipped`). A `conversation_summary` worker runs in the
  nightly window (default 23:00–05:00, `/kb/memory/schedule`) with the model from `/kb/memory/model`
  (empty `model_id` = automatic summaries off) and extracts **facts** (`subject`/`predicate`/`object`,
  `confidence`, `evidence`, `last_seen_at`, `created_by`, e.g. `curation_auto_approve`). Riskier ones
  become **proposals** (`risk_level`) waiting for approve/reject.
- **Eviction:** none found — no TTL, size cap or retention setting. Facts are replaced by newer facts
  (`supersedes_fact_id`, `status` other than `active`) rather than aged out; removal is explicit
  (`/kb/delete-memory`, `DELETE /kb/conversation_days/{day}`, `DELETE /kb/memory/facts/{id}`).
- **Memory scope (added in the 2026-10 TiinyOS update, kb 59 endpoints):** `GET/PUT /kb/memory/scope`, body
  `{"scope": "all" | "tiinyos"}`. The spec describes it as the *summary scope*: `tiinyos` "summarizes TiinyOS
  client chats only", `all` "summarizes every LLM output". The GET also reports `supported_scopes` and
  `origin_tagging` (true here).
- **Every chat sent to the gateway is captured** (tested 2026-10-27, device services 0.1.36), not only TiinyOS's own:
  on an idle device the day's `/kb/conversation_days/{day}` entry didn't change for 9 minutes; one chat sent
  straight to the gateway's `/v1/chat/completions` changed its `content_updated_at` 14 s later. Captures are batched
  (whole minutes). The API doesn't return the text (`journal_text` stays empty while queued; `/kb/files/{source_id}`
  404s for the day file) and TiinyOS doesn't show it. Without a summary model nothing becomes memory, but the days
  stay `queued`. Switching the scope to `tiinyos` doesn't stop the capture. `DELETE /kb/conversation_days/{day}`
  removes a day. Details: [tiiny-api-notes `docs/PRIVACY.md`](https://github.com/thezolon/tiiny-api-notes/blob/main/docs/PRIVACY.md).

## On-device assistant: connectors and MCP

From Tiiny's docs (**docs**), not tested here.

| method | path | what |
|---|---|---|
| GET | `/v1/{gmail\|outlook\|calendar\|outlook/calendar}/status`, `/auth-url` | OAuth email/calendar connectors |
| DELETE | `/v1/{connector}/connection` | disconnect |
| POST | `/v1/telegram/check-with-token`, `/v1/discord/check-with-token`, `/v2/x/check-with-token` | verify bot/API tokens |
| PATCH | `/v1/config/{telegram\|discord\|email\|x\|whatsapp}`, `/v1/config/channels/{…}` | save connector settings |
| POST | `/v1/email/imap/verify` | check IMAP settings |
| POST / GET | `/v1/whatsapp/qr`, `/v1/whatsapp/bridge/status`, `/bridge/logout` | WhatsApp bridge |
| GET / POST / DELETE | `/v1/mcp/servers`, `/v1/mcp/servers/import-json`, `/v1/mcp/servers/{id}`, `/{id}/check` | custom MCP servers |
| GET / POST | `/v1/mcp/tools`, `/v1/mcp/tools/call` | MCP tools (**app**) |
| GET | `/api/v1/chat/history/`, `/sessions`; DELETE `/{session_id}` | TiinyOS chat history (**spec**) |

## Account and pairing

`/api/v1/account/*` (auth, mail codes, passwords, recovery keys, device name, feedback),
`/api/v1/connect` (pair a client), `/api/v1/auth/init`, `/api/v1/auth/login`: see
[api/gateway.md](api/gateway.md) (**spec**) and the TiinyOS docs. The studio doesn't use these.

## Apps

`GET /api/v1/apps`, `/api/v1/apps/icons`; `GET /api/v1/webapp/`, `/running`, `POST /start`, `/stop` (**spec**);
`/api/services`, `/api/services/{id}`, `/download/{id}/status`, `/updates/check`, `/resource-usage/ws`
(**docs**/**app**): the app farm.

## Known quirks (TiinyOS 0.1.35 to 0.1.38)

- **TiinyOS 0.1.60** (desktop app 1.1.0, device update of 2026-11-29; checked 2026-11-29 with GET probes of every
  route in the PC Service's specs on port 80 and on `127.0.0.1:60000`, a full `api_test.py` run (20/22: both failures
  the script's own use of removed routes) and `tts_check.py` in tiiny-api-notes):
  - **Gone:** `/openapi.json`, `/docs`, `/redoc` on port 80; `/api/v1/sys/status`, `/sys/performance`,
    `/sys/storage/llm`; **`/api/v1/sys/shutdown/` and `/reboot/`** (power is now `POST /upgrade/api/v2/device/shutdown`
    or `/reboot`, see System and power); the version, device name and settings in `/api/v1/sys/device_info`.
  - **Still on port 80, unchanged:** the model service (`/api/v1/models/*`, `/api/v1/npu/status`, `/v1/*`, Ollama
    `/api/tags`, `/api/ps`), `/kb/*` (+ `/kb/docs`, `/kb/openapi.json`), `/api/services`, `/api/v1/sys/device_info`,
    `/sys/storage`, `/sys/ac_power/`. The new `/services/<backend>/…` prefixes answer the same as the old routes.
  - **New:** the version at `GET /upgrade/api/v2/device` (`data.versions.current`); `GET /health`; five vault
    `/doc/*` routes (see [api/kb.md](api/kb.md)); the PC Service front on `127.0.0.1:60000`.
  - **Fixed:** the voice-model sentence bug below; GLM-OCR through `/v1/chat/completions` (`/v1/ocr` answers 400 and
    names that route); an unknown `voice` answers 400 instead of 500.
  - **New quirk:** Parakeet refuses a language hint (400 "Language hints are not supported by the selected ASR model;
    use language=auto"): send `language: auto` or leave it out.
  - **Fixed in the studio:** the free-space figure and guard now read `/api/v1/sys/storage`. Power off asks `GET
    /upgrade/api/v2/device` first and uses `POST /upgrade/api/v2/device/shutdown` when `allowed_actions` lists
    `shutdown` (Settings shows the button only then), and the old `/api/v1/sys/shutdown/` when the v2 service is
    missing (404, TiinyOS 0.1.39). When the speech-to-text model refuses the language hint ("use language=auto"), the
    transcription asks again with `language: auto` and keeps it for the recording's other parts. Nothing in the studio
    reads the TiinyOS version from `device_info`; `tools/api_snapshot.py` already asks `/upgrade/api/v2/device` first.
    GLM-OCR reads through the gateway's chat route when `/v1/ocr` says to (every link), its own port only on 0.1.39.

- One request at a time; images are one per request (`n` > 1 fails).
- Port 80 returns 502 until the TiinyOS app has connected since boot (or `tiiny login` from the Tiiny CLI has run).
- Over USB only port 80 (and 3588) is open: no model ports, so no SongGeneration direct route (separate tracks,
  exact-length songs), and up to 0.1.39 no GLM-OCR (0.1.60's gateway routes it). The USB /30 is derived from the serial and can land in
  Docker's `172.17.x.x`.
- Hunyuan3D `background` stage fails (BriefNet missing; still on 0.1.37); SongGeneration style reference fails
  (`xh2a backend fail`); it works on the current TiinyOS (tested 2026-11-21). Which models take one: `model_info.model.
  supported_prompt_sources` in `/v1/music/info` (SongGeneration-v2: `reference_audio_base64`; AceStep-XL: that and
  `source_audio_base64` for cover/repaint; YuE2: none). SongGeneration refuses a clip under 10 s (the job fails with
  just "Request failed") and took 10-120 s, 48 kHz mono or 44.1 kHz stereo, direct and through the gateway (a 15 MB
  body); the clip's length doesn't change the render time; the same clip and seed give the same song, and audio past
  30 s changes the result. AceStep-XL (mixed only, so with lyrics) took 5-120 s. The result moves toward the
  reference's sound.
- **Song models** (tested 2026-10-30, 0.1.38): `/v1/music/info?model=` gives `service_name` (`SongGenerationTTMService`,
  `AceStepTTMService`, `YuE2TTMService`, `FoundationTTMService`), `default_config` (steps, temperature, top_k, top_p),
  per-task `defaults`, and `model_info.model` (`codec_llm_duration` = longest song in seconds: AceStep 480,
  SongGeneration 270, YuE2 0; `max_decoder_steps`: AceStep 20). The `config_schema` groups (`common`, `ace_step`, `yue2`)
  aren't model-specific: SongGeneration lists the `ace_step` group too. AceStep and YuE2 take only the plain
  `/v1/music/generate` ("… preview generation is not implemented"; YuE2: a 15 s request gave 23 s in 93 s; a 30 s
  request with a verse and a chorus took 316 s over USB (2026-11-18, YuE2-3B, load 10 s), so plan on ~10 s per requested
  second: a 270 s song is ~45 minutes). The answer to that one long request arrived normally over USB; a plain-gateway
  song's session shows in `/v1/music/sessions` only once it's `completed`, and is gone once the answer was sent (the fake
  does the same; a song whose answer was lost stays listed, which is what the studio's recovery looks for). **On 0.1.62** (checked
  2026-12-16) sessions stay listed for weeks (a user saw songs made in TiinySound counted too), but their download answers
  404 "Generated audio for this music session is not available in the gateway cache. Please generate again before
  downloading." The studio notes such a session as seen and doesn't ask again. AceStep's own
  settings go **nested** in `config.ace_step` (`bpm` number, `key_scale` "G major", `time_signature` "4",
  `vocal_language`, `negative_prompt`); at the top of `config` they're refused ("Extra inputs are not permitted").
- **Voice models** (tested 2026-10-30, 0.1.38, `POST /v1/audio/speech`): a built-in speaker goes in `voice` (Qwen3-TTS
  CustomVoice: aiden, dylan, eric, ono_anna, ryan, serena, sohee, uncle_fu, vivian; an unknown name: `Unsupported
  speaker`), a voice description in `instruct` (VoiceDesign; required), a clone in `ref_audio` + `ref_text` (Base);
  `language` works for all. CustomVoice reports `support_instruct` but rejects `instruct` ("voice_design is not
  supported"). Supertonic-3 failed through the gateway whatever it was sent on 0.1.38 ("The upstream TTS model failed"; its
  container answered directly over Wi-Fi when called by its own name `Supertonic-3`). **Fixed on 0.1.39** (tested
  2026-11-22): `POST /v1/audio/speech` with the store id answers a WAV. It refuses `speed` other than 1.0 (400 "Unsupported
  speed: 1.2. Only 1.0 is supported") although its capabilities report `support_speed`; the studio sends no `speed`. MOSS-TTS-Nano speaks with `voice: default`; cloning fails (the gateway demands
  `ref_text`, the container refuses it).
- **Fixed in 0.1.60** (tested 2026-11-29, same model builds, `tts_check.py --repeat 2`): every voice model answers
  200 through the gateway and gives the same audio as its own port, with and without `stream`; one sentence works.
  What follows is how it was on 0.1.39.
  **Five voice models lost sentences through the gateway** (tested 2026-11-22, 0.1.39, model builds 20261106;
  repro: `python tools/tts_check.py` in tiiny-api-notes, which transcribes every clip with Parakeet).
  Affected: MOSS-TTS-Nano, OmniVoice, VoxCPM2, Qwen3-TTS CustomVoice and VibeVoice-Realtime-0.5B. Through
  `POST /v1/audio/speech` on :80:
  - One plain sentence answers an instant 500 "The upstream TTS model failed." almost every time. With
    `stream: true` it sometimes answers 200 with an empty body.
  - About half of multi-sentence requests also answer 500. The others answer **200 with a valid WAV**, but **the last
    sentence is missing** or **moved to the front**, with or without `stream`. So a 200 + `RIFF` check doesn't catch it.
  - The trailing-space trick that `tts_text` relies on ("How are you. ") only helps about half the time.
  - The model's own port (Wi-Fi/LAN only) and `tiiny run tts` return the full text, in order, every time.

  Kokoro-82M and Supertonic-3 are complete on every route. VibeVoice-1.5B sounds the same on both routes (its
  occasional doubled or skipped word is the model's). Supertonic's own port wants its own name (`model_config.id`), not
  the store id. VoxCPM2 has no preset speakers (own port: "Unsupported speaker: alloy"). Through the gateway, VoxCPM2
  also gives 500 for any `voice`, for `instruct` and for `response_format` mp3; mp3 works on its own port. The gateway
  takes only `wav`, `pcm` and `mp3` (400 for opus or flac). `tiiny run tts -o x.mp3` writes WAV audio.

  **The studio's speech job** (`speech.rs`) asks `GET /upgrade/api/v2/device` first (it answers from 0.1.60 on). On
  0.1.60 it speaks through the gateway only. Up to 0.1.39 (404 there) it uses the model's own port first wherever the
  link reaches it, and the gateway when it can't (USB) or the own port fails; over USB the Speak panel then warns when
  one of these five is picked and suggests Kokoro-82M or Supertonic-3.
- **Thinking** (tested 2026-10-30, 0.1.38): follow the model's `thinking` object, not its name. `toggleable` models
  (Qwen3.5/3.6) switch with `chat_template_kwargs.enable_thinking` (off: no reasoning, ~10x faster); `reasoning_effort`
  changes nothing for them. gpt-oss (`toggleable: false`, levels low/medium/high) reasons whatever it's sent and no longer
  rejects `enable_thinking`; neither `reasoning_effort` nor `chat_template_kwargs.reasoning_effort` changed its reasoning
  reliably. `supported: false` models (Qwen3-4B-Instruct) never reason.
- **3D models differ; read `/v1/3d/capabilities`** (tested 2026-10-29, TiinyOS 0.1.37). Its `inputs` name what each
  stage takes: Hunyuan3D-2.1 `simplify: [mesh]`, `texture: [image, mesh]`, `export: [material_artifact, mesh_glb]`;
  TRELLIS.2-4B `simplify: [shape_artifact]`, `texture: [shape_artifact]`,
  `export: [geometry_artifact, material_artifact, mesh_glb, shape_artifact]` (required: material, shape). The task
  form's fields are `image, mesh, material, file, shape_artifact, geometry_artifact`, so `material_artifact` goes in
  `material` and `mesh_glb` in `mesh`. A stage's output artifact of type `X` is the next stage's `X_artifact`.
  TRELLIS also lists `stage_specs` (each stage's params and controls; it rejects others) and returns its artifacts
  **by id, not inline**: fetch them from `GET /v1/3d/tasks/{task}/artifacts/{artifact_id}` (shape ≈ 40 MB zip,
  geometry/material ≈ 20 MB zips, the final GLB ≈ 7 MB). Its shape and simplify stages also offer a `*_preview` GLB.
  Timings (mug, draft/fast): shape 200 s, simplify 17 s, texture 98 s, export 43 s. TRELLIS's `background` stage
  fails like Hunyuan's (BriefNet missing).
  `output_precisions`: Hunyuan3D gives `octree_resolution` (192/288/384); TRELLIS.2 gives `pipeline_type` 512/512/1024 with
  `effective` (its draft is `standard`). Both list `inference_qualities` and `asset_qualities` (fast/balance/quality)
  and accept `asset_quality` (tested 2026-10-30, 0.1.38). FLUX.2-klein-4B-Background-Remove, as a cut-out, returns RGB on
  white (no alpha): TRELLIS.2 builds the subject from it, Hunyuan3D builds the white square.
  With two 3D models loaded, `/v1/3d/*` without a model goes to either one: add `?model=<id>` (URL-encoded) to every
  call (capabilities, tasks, polling, cancel, artifacts). Chained by reference, `input_refs` is a JSON form field:
  `{"shape_artifact": {"task_id": "…", "artifact_id": "…"}}` (a bare id is refused).
- Hunyuan3D `shape` reads the alpha channel and treats every pixel that isn't fully transparent as the subject: a
  cut-out whose background has faint alpha (1-2, typical of an image model's output) comes out as a flat card, and
  an opaque picture as a slab. The studio sets alpha < 32 to 0 before sending (tested 2026-10-29).
- Plain `/v1/music/generate` fails for SongGeneration ("Session not found"); `/resume` ignores `seconds_total`.
- **The video model can load next to others, then fail its first render** (reported 2026-11-04, MiniMax-H3-Turbo):
  the clip fails with `Weight installation failed at 0x…: status=UNINITIALIZED(1)` because the NPU has no room left for
  its weights. Unloading the other models and rendering again works. The studio explains this error and keeps the raw
  text after it.
- **MiniMax-H3-Turbo's 2026-12 package renders only the lengths it lists** (tested 2026-12-17, 0.1.62): `frames` in
  `/v1/video/info`, 124, 141, 158 … up to 362 at 768p and 192 at 480p, at 24 fps. `seconds` becomes
  `int(seconds * 24) + 1` frames, so no whole second matches: the submit answers `queued` and the clip fails at once
  with "MiniMax package supports 124..362 frames in increments of 17 for 768x1344". An integer `frames` in the POST
  works and wins over `seconds` (`num_frames` is ignored). `fps` and `seconds` stay null until the clip is completed.
- **Its clips are AV1 unless asked otherwise** (same package), which macOS 27.3 can't decode on an M1 Mac: media error 4
  in an app's web view. `codec: "h264"` in the POST gives H.264, which plays; a word it doesn't know fails the clip with
  "codec must be av1, vp9 or h264". The sound is AAC in both.
- **How long a clip takes** (same package, 4 steps): 170 s for 124 frames at 480x480, 278 s for 192 there, 643 s for 124
  at 768x768 and 1631 s for 124 at 768x1344. That is about 40 + 2.2 n + 0.08 n^2 seconds, n being the pixels of all its
  frames in millions (width x height x frames / 1e6). By this formula the longest clips at 768p need more than the hour
  a render may take (next point): 362 frames at 768x768 about 70 minutes.
- **Video renders stop after 1 hour** (tested 2026-11-01, 0.1.38, MiniMax-H3-Turbo, 1344x768, 7 s, 8 steps, which
  would have needed about 2 hours): after exactly 60 minutes `GET /v1/videos/{id}` reports `status: failed` with
  `error: {code: GENERATION_TIMEOUT, message: "video generation exceeded the gateway time limit"}` (here at 30%), **but
  the render goes on**: the NPU stays at 100% with nothing else running. `DELETE /v1/videos/{id}` answers
  `deleted: true` and doesn't stop it. `POST /api/v1/models/{id}/stop` on the video model did, though the call
  didn't answer within 60 s, and afterwards **no model was loaded at all** (every other model was unloaded too) and
  `/api/v1/npu/status` reported `hm_smi_available: false` for a few minutes. Keep renders well under an hour: 7 s at
  832x480 with 4 steps takes about 12 minutes.
