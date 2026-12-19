# Tiiny Studio

<p align="center"><a href="docs/video/tiiny-studio.mp4"><img src="docs/video/tiiny-studio.jpg" width="640" alt="Watch the Tiiny Studio video: a chat reply with two pictures of a samoyed astronaut, made on a Tiiny Pocket"></a></p>
<p align="center"><b><a href="docs/video/tiiny-studio.mp4">▶ Watch the video</a></b> (42 seconds, with sound): what Tiiny Studio does and why it runs on your own network</p>

A local media studio for the **[Tiiny Pocket](https://tiiny.ai)**, a pocket-sized device that runs AI models on
its own NPU. Tiiny Studio comes as a desktop app for Windows, macOS and Linux, or a small server for your home
network (Docker). It drives the models on your Tiiny over your own network: create and edit images, clone voices, make music
loops and full songs, transcribe audio, turn pictures into textured 3D models, and make short videos with sound.
Nothing leaves your network.

Showcase and discussion: [Tiiny Studio on TiinyVerse](https://tiinyverse.com/posts/5abfe45c-3cf0-4f53-88ab-b397741702c3) · [Tiiny Discord](https://discord.com/invite/R5CHUuXy4A) (#project-showcase → Tiiny Studio).

<p align="center"><img src="docs/screenshots/chat.webp" width="640" alt="Chat: asked in plain words for a samoyed astronaut, the chat model made two pictures on the Tiiny and showed them in the reply"></p>
<p align="center"><b>Chat</b>: ask in plain words; it makes the pictures on the Tiiny (swapping models if it needs the room) and shows them in the reply</p>

| | |
|---|---|
| ![Image: an edit made on the Tiiny, with the toolbar to edit, vary, compare or make it 3D](docs/screenshots/image.webp) | ![3D: the finished textured model in the viewer](docs/screenshots/3d-model.webp) |
| **Image**: create and edit on the Tiiny (HiDream here) | **3D**: the same dog as a textured GLB, made in 6 minutes |
| ![3D: a model being built, with its stages and a Cancel button](docs/screenshots/3d-building.webp) | ![Audio: a recording transcribed, with voice cloning on the left](docs/screenshots/audio.webp) |
| **3D** while it builds: shape → simplify → texture → export | **Audio**: voices, loops, songs and transcription |
| ![Models panel on the Model Store tab: models the Tiiny can download, each with its size, NPU share, features and a Download button](docs/screenshots/models.webp) | ![Song: a one-minute instrumental made on the Tiiny, with save, MP3 and vary](docs/screenshots/song.webp) |
| **Models**: the Model Store (download, queue, update, delete), plus loading and NPU memory | **Songs**: lyrics or instrumental, saved as WAV or MP3 |

- **Image**: create from a prompt, or a new picture that uses up to 10 of yours as references
  ("the mug from image 1 in a cafe", in any shape); edit with plain-language instructions; circle an area to change;
  up to 10 reference images; transparent PNGs; before/after compare; ×4 variations shown as a grid;
  **Text** mode reads the text in pictures and documents you drop, paste or browse, or in a gallery
  image: photos, scans and screenshots (any format the browser opens, plus multi-page TIFF), PDF, Word,
  PowerPoint, Excel, OpenDocument, EPUB, RTF, HTML and plain text. Text that's already in a file is read
  directly; scanned pages and pictures inside documents go through OCR one page at a time, with progress
  and a Stop button (up to 50 pages per run). Show it as plain text or Markdown, which keeps headings,
  lists and tables from documents, gives pages, slides and sheets their own sections, and guesses PDF
  headings from font size (scans stay plain paragraphs); copy it or save a .txt/.md. A document with
  pictures saves as a .zip: the note plus an attachments/ folder, with each picture embedded where it
  was (unzip it into an Obsidian vault or any notes folder). Nothing is saved. OCR uses PP-OCRv6
  Small/Medium or GLM-OCR (on TiinyOS 0.1.39 and earlier GLM-OCR needs Wi-Fi/LAN). Not supported:
  old binary Office files (.doc/.xls/.ppt) and iPhone HEIC photos.
- **Chat**: talk to the loaded model with streaming replies and an optional thinking view (a switch for models that
  can turn it off, "Always thinks" for ones that can't); attach
  pictures and documents; speak your message; and let it make things: create or edit images, read text
  aloud in your saved voice, make loops and song previews. When a tool needs a model that doesn't fit
  next to the chat model, the studio unloads the chat model, loads the tool's model, does the work, and
  loads the chat model back. Chats are saved in the studio's data folder (or not, if you switch that off) and
  each delete removes the conversation completely.
- **Audio**: voice cloning from a few seconds of speech (with a saved voice library, and long text
  voiced in parts and joined), built-in voices (Qwen3-CustomVoice, MOSS-TTS-Nano) or a voice you describe
  (Qwen3-VoiceDesign); tempo- and key-locked loops; full songs with lyrics, instrumental, vocals only or
  separate tracks (SongGeneration, with an 8-second preview you can continue to the full song; AceStep with
  tempo, key and language; YuE2), an optional style reference for SongGeneration and AceStep (up to 30 s of music
  it borrows the feel from) and an MP3 copy; transcription in 30 languages. Each panel shows what the
  loaded model can do.
- **3D** with Hunyuan3D-2.1 or TRELLIS.2-4B: image → shape → simplify → PBR texture → GLB, with an interactive
  viewer. **Cut out the subject first** (on by default): Qwen-Image puts the subject on a transparent background
  before the shape is built, since the 3D model otherwise builds the background too, as the floating shards around
  the dog above show.
- **Video** with MiniMax-H3-Turbo: a prompt, or a picture to start from (**Animate** on any image), to a short clip
  with matching sound, wide or tall, 480p or 768p. Slow on the device: about 7 minutes for 2 seconds at 480p.
- **Helpers**: improve a prompt, describe an image, write lyrics, suggest loop tags. The studio loads the chat
  model they need and puts your models back afterwards (Settings → Model swapping).
- **Gallery** (every workspace): search, smart search by meaning (the device's embedding model;
  vectors kept in memory only), ★ favorites, select several to delete or download as a zip.
- **Power off** the Tiiny from Settings (the same call the TiinyOS app makes).
- **Models panel**: load and unload any installed model (or all at once), see the NPU memory budget
  and live device activity (NPU busy %, memory, CPU/RAM; power and temperature too when the
  on-device dashboard on port 9109 runs), and get a prompt when something has to be unloaded.
- **Model Store** (in the Models panel): browse every model the Tiiny's store offers with all of its details, download
  one with progress (pause, resume, cancel), line up more in a **download queue** that runs them one after another
  (remove one, or clear the queue; it keeps going with the window closed), see which installed models have an update
  and install them (one or all), and delete models you don't use, with the Tiiny's free storage shown. The Tiiny downloads over its
  own Wi-Fi, even when the studio is connected by USB. A loaded or busy model is never deleted or updated, and every
  download, update and delete asks first.
- The UI adapts to each model's capabilities (for example, Edit is locked for create-only models),
  and remembers steps, guidance, size and negative prompt per image model.

It's written in Rust (one server library used by both the desktop app and the Docker image) with a vanilla-JS
front end.

## Install

Pick one. On first run the studio asks for your Tiiny's **address** and **API key**
([docs/CONNECTING.md](docs/CONNECTING.md) shows where TiinyOS lists them).

### 1. The desktop app (easiest: nothing else to install)

From the [Releases](../../releases) page, download the installer for your computer:

| your computer | file |
|---|---|
| Windows 10/11 | `Tiiny-Studio_<version>_x64-setup.exe` (or the `.msi`) |
| Windows 11 on ARM | `Tiiny-Studio_<version>_arm64-setup.exe` (or the `.msi`) |
| Mac with Apple Silicon (M1 and later) | `Tiiny-Studio_<version>_aarch64.dmg` |
| Mac with an Intel processor | `Tiiny-Studio_<version>_x64.dmg` |
| Linux (most PCs) | `Tiiny-Studio_<version>_amd64.deb` (Debian, Ubuntu), `Tiiny-Studio-<version>-1.x86_64.rpm` (Fedora) or `…_amd64.AppImage` |
| Linux on ARM (e.g. Raspberry Pi 5) | `Tiiny-Studio_<version>_arm64.deb`, `Tiiny-Studio-<version>-1.aarch64.rpm` or `…_aarch64.AppImage` |

> **Tested so far:** only the **Windows x64** app and the **Docker** image (amd64) have been tested on real
> machines with a real Tiiny. The macOS, Linux and Windows ARM apps are built and smoke-tested automatically but
> haven't been tried by hand yet; reports are welcome (see [ROADMAP.md](ROADMAP.md)).

> **Checking a download** (releases after 0.7.3): every file attached to a release, and the Docker image, comes with a
> signed record that this repository's release workflow built it from this repository's code. With the
> [GitHub CLI](https://cli.github.com) (logged in with `gh auth login`):
> `gh attestation verify <file> --repo thezolon/tiiny-studio --signer-workflow thezolon/tiiny-studio/.github/workflows/release.yml`,
> or for Docker `gh attestation verify oci://ghcr.io/thezolon/tiiny-studio:<version> --repo thezolon/tiiny-studio`.
> Checksums are in `SHA256SUMS.txt`.

- **Windows:** run the setup (no admin rights needed; it installs for you only). The first time, Windows may
  say *"Windows protected your PC"* because the app isn't code-signed: click **More info → Run anyway**. Start
  it from the Start menu. To update, run a newer setup over it.
- **macOS:** open the `.dmg` and drag Tiiny Studio to Applications. The app isn't notarized by Apple yet, so macOS
  says it **"is damaged and can't be opened"** (it isn't; it's the quarantine flag macOS puts on downloads, and
  right-click → Open doesn't get past it on recent macOS). Clear the flag once in Terminal, then open it normally:
  `xattr -cr "/Applications/Tiiny Studio.app"`
- **Linux:** `sudo apt install ./Tiiny-Studio_<version>_amd64.deb` (Debian, Ubuntu) or
  `sudo dnf install ./Tiiny-Studio-<version>-1.x86_64.rpm` (Fedora), or make the AppImage executable (`chmod +x`) and
  run it. Needs WebKitGTK 4.1 (installed with most desktops). The `.deb` and `.rpm` use your system's own WebKitGTK;
  if the AppImage's window goes white or blank, use one of those, or start the AppImage with
  `WEBKIT_DISABLE_DMABUF_RENDERER=1`.

The studio opens in its own window and puts an icon in the tray (open, results folder, start at login,
power off the Tiiny, quit). Only this computer can reach it. Your results and settings are kept in
`%APPDATA%\Tiiny Studio` (Windows), `~/Library/Application Support/Tiiny Studio` (macOS) or
`~/.local/share/tiiny-studio` (Linux). It works over every connection, the USB cable included.

### 2. Docker (a home server: use it from phones and other computers)

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS) or Docker
Engine with the Compose plugin (Linux). Download the source zip from Releases (or `git clone` this
repo), then in that folder:

```
docker compose up -d
```

Open <http://localhost:7860>. That pulls the prebuilt image (Intel and ARM). On Linux, run `mkdir data` first so
the files the studio saves belong to you. To update: `docker compose pull && docker compose up -d`. To build from
the source instead: `docker compose up -d --build`. To let other devices in, see [Configuration](#configuration).

USB note: if your Tiiny's USB address is `172.17.x.x`, Docker can't reach it (that's Docker's own
network); use the desktop app, or move Docker's network as the connection guide explains.

### 3. From source

The server: `cd rust && cargo run --release -p studio-server` (a current stable Rust), then open <http://localhost:7860>.
The desktop app: `cd rust/studio-desktop && cargo tauri build` (needs the Tauri CLI; on Linux, WebKitGTK). It listens on
`127.0.0.1:7861` (a free port instead if that one is taken).

Data goes to `./data`.

## Configuration

| setting | where | notes |
|---|---|---|
| Devices (address + API key) | **Settings** (gear icon), saved to `data/config.json` | Save each way you reach your Tiiny (home Wi-Fi, phone hotspot, USB). With auto-switch on, the studio uses the first device in the list that answers (checked every 20 s) and comes back to a preferred one when it returns; a device you pick with **Use** stays until it stops answering. Each key is only sent to its own address and never to the browser. `TIINY_URL` / `TIINY_KEY` seed the first device. |
| `STUDIO_BIND` | `.env` (copy `.env.example`) | Who can open the studio. Default `127.0.0.1`, meaning only this computer. `0.0.0.0` opens it to your network. |
| `STUDIO_PASSWORD` | `.env` | Optional. Makes the browser ask for a password (any username). Set one if you open the studio to your network. |
| `STUDIO_HOSTS` | `.env` | Optional, with network access on: extra names the studio answers to, comma separated, e.g. `studio.example.org` for a reverse proxy. Without it the studio answers at IP addresses, `localhost`, one-word names (`http://nas:7860`) and `.local`, `.lan`, `.home`, `.home.arpa`, `.fritz.box`, `.internal` and Tailscale (`.ts.net`) names, and refuses other domain names (that is what stops a website from re-pointing its own domain at the studio). |
| `PORT`, `DATA_DIR`, `HOST` | env | Default `7860`, `./data` (Docker: `/data`, mounted from `./data`) and, for native runs, `127.0.0.1`. |

**Network access is off by default.** Out of the box only the computer running the studio can open
it. To use it from a phone or another PC, put `STUDIO_BIND=0.0.0.0` and a `STUDIO_PASSWORD` in
`.env`, then `docker compose up -d` (for a native run, `HOST=0.0.0.0`). Settings shows which mode is
on, and warns if the network is open without a password. On Windows you may also need to allow
port 7860 through the firewall.

**Other websites can't use it.** The studio refuses changes sent from other web pages, and while network access is
off it only answers at `localhost`/`127.0.0.1`, so a page you visit can't reach it through a trick domain. If you put
the studio behind a reverse proxy or open it by a hostname, turn network access on (and set a password) and list the name in `STUDIO_HOSTS`.

**On a network: password, plain HTTP, reverse proxy.** The password is HTTP basic auth, and the studio speaks plain
HTTP, so on Wi-Fi or a shared LAN anyone who can sniff the traffic can read it (and everything you make). That is fine
on a home network you trust; for anything beyond that, put a reverse proxy that does TLS in front (Caddy, nginx,
Traefik), list its name in `STUDIO_HOSTS`, and keep the studio itself bound to `127.0.0.1` or the proxy's network. After
ten wrong passwords in a row (or wrong MCP tokens) the studio slows further attempts down (answers 429 for a growing
time, up to a minute), so pick a password that isn't guessable. On Linux and macOS the data folder (outside Docker) is made readable by its
owner only.

## Agents (MCP)

The Rust studio (desktop app and Docker) can act as an [MCP](https://modelcontextprotocol.io) server, so agents
(Claude, Cline, Hermes, your own scripts) can make images, speech, loops, songs, 3D models and video through it,
using the studio's one job queue, model loading and gallery. **It is off by default.**

1. **Settings → Agents (MCP)**, switch on *Let agents use the studio (MCP)*. The studio shows the endpoint and a
   token of its own, separate from `STUDIO_PASSWORD`. The endpoint is `http://localhost:7860/mcp` with Docker (or
   a native server) and `http://localhost:7861/mcp` in the desktop app, which keeps port 7861 from one start to the next
   (it only takes another free port if 7861 is in use, and then the address shown in Settings is the one to use).
   *New token* replaces the token and locks out agents that have the old one.
2. Give your agent the endpoint and the token (as `Authorization: Bearer <token>`). For Claude Code (Docker; use
   port 7861 for the desktop app):

   ```
   claude mcp add --transport http tiiny-studio http://localhost:7860/mcp --header "Authorization: Bearer <token>"
   ```

Tools: `create_image`, `edit_image`, `read_document`, `speak`, `clone_voice`, `transcribe`, `make_loop`, `make_song`,
`make_3d`, `make_video`, `chat` (the studio's chat with its tools), `list_models`, `load_model`, `unload_model`,
`get_job` and `cancel_job`. A make tool queues a job and returns its `job_id` at once; the agent polls `get_job` until it
is done, and gets links to the files (a small PNG also comes back inline). A model has to be loaded first: the agent
is told to call `load_model`. Agents are marked as "Agent: ..." in the studio's jobs menu, may have 5 jobs going at
once and 30 tool calls a minute.

What an agent can and can't see: only the jobs it started itself. There is no tool that lists or reads your gallery,
chats or vault, and `get_job` refuses job ids it didn't start. It can see which models are installed and the names of
your saved voices, and it can make any text in one of those voices (that is how `speak` works with them; if you don't
want that, don't switch MCP on). It can't download, update or delete models: that stays in the Models panel, behind a
confirm. Text that comes back (transcripts, OCR, chat replies, job and device error text) is wrapped in
`<untrusted>` tags and screened for prompt injection; a suspicious one is flagged in the result, never dropped. Links to
result files use the address the agent called, and need the studio password if you set one. Like the rest of the
studio, MCP only answers on this computer unless you open the studio to your network.

These limits are limits on what the MCP tools offer, not a sandbox. The studio's normal web API on the same port is open
unless you set `STUDIO_PASSWORD`, so an agent that can make its own HTTP requests (a fetch or curl tool, a shell) is not
held back by them. If you run agents like that, set `STUDIO_PASSWORD`, and treat the agent as trusted with the studio.
In chat, a reply to a message with a suspected prompt injection in an attachment is made with the chat tools switched off (an earlier flagged attachment stays marked, but doesn't switch the tools off for later messages).

## Privacy

Everything the studio saves stays on your machine: results, prompts, sources and voices live only in
`data/`, and requests go only to your Tiiny. The one exception: the studio may ask GitHub once a day which version
is the latest (one anonymous request, nothing about you or your Tiiny). Nothing is sent until you answer a one-time
question ("Check for updates automatically?") on first launch; you can change the answer in Settings, and it is
off in Docker. New pictures, songs and videos carry their prompt (or spoken text), model and seed inside the file;
**Settings → Write prompts into files** turns that off for files made from then on (the model and seed are still written).

- **Deleting a result removes all of it**: the gallery entry with its prompt and settings, the output
  and source files, the server's in-memory copy of the job, and the browser's copy (images are served
  with `Cache-Control: no-store`).
- **Settings → Delete everything** wipes every result, source, saved voice and saved chat in one step. Device
  settings are kept.
- **Documents are read in memory.** PDFs and TIFFs are opened in the browser; other documents are
  unpacked by the studio's server without being written to disk, and the text isn't stored anywhere.
- **Nothing is kept behind your back.** Typed text, lyrics and style drafts stay in the page's memory,
  not browser storage. Transcribing a voice clip for cloning is a throwaway job that's never saved.
  Server logs record request paths only, never prompts.
- **Your Tiiny keeps its own copy of chats.** Since TiinyOS 0.1.36 the Tiiny's vault (its memory service)
  stores every chat that goes through the device's gateway as full text, in one "conversation day" per day:
  prompts and replies from any app, this studio's chats and chat helpers included. The vault's memory scope
  setting doesn't change that. TiinyOS doesn't show these days, but you can delete one through the device's API
  (`DELETE /kb/conversation_days/{day}`); see [What your Tiiny keeps](docs/CONNECTING.md#what-your-tiiny-keeps)
  and the findings in [tiiny-api-notes](https://github.com/thezolon/tiiny-api-notes) (`docs/PRIVACY.md`).
- **Deleted files are overwritten with zeros before removal.** That's a best effort: SSDs and some
  file systems can keep old copies of the blocks, so for strong guarantees keep `data/` on an
  encrypted drive (for example BitLocker or FileVault).

## How it works

- **One job at a time.** The Tiiny serves one request at a time; running different models side
  by side just slows all of them (a 30 s song took 285 s next to a 3D job vs 96 s alone). Every
  job (image, audio, 3D, video, helper) waits in a single server-side queue and shows its place in line.
- **Jobs live on the server**, so a long song or 3D model keeps going if you reload or close the
  page. Queue as many as you like (a night of videos): the jobs menu shows when each one should start and finish,
  the desktop app keeps the computer awake while they run, and a short drop in the connection doesn't end them.
  Results the studio missed (it was closed mid-render) are saved from the Tiiny the next time it starts. Jobs won't
  start when the Tiiny has under 2 GB free. Results, voices and sources are stored in `data/` (`history.json`,
  `voices.json`, `images/`).
- **Works on Wi-Fi/LAN and USB.** Images, chat, transcription, voice cloning, OCR, 3D and music go
  through the device's gateway (port 80), which every connection exposes. Over USB the models' own
  ports are blocked, so songs come from the gateway's preview route (no separate tracks) and, up to
  TiinyOS 0.1.39, GLM-OCR is unavailable; the studio says so where it matters.

| file | what |
|---|---|
| `rust/studio-core/` | the server: routes, device client and settings, job queue, media jobs, chat and tools, documents, untrusted-content screening |
| `rust/studio-server/` | `tiiny-studio-server`, the headless server (Docker, home server) |
| `rust/studio-desktop/` | the desktop app (Tauri 2): window, tray, downloads, clipboard |
| `static/index.html` | shell, Image workspace, Models panel |
| `static/settings.js` | device settings and first-run setup |
| `static/update.js` | the "new version is available" notice and its Settings switch |
| `static/shared.js` | workspaces, job polling, model gating, audio helpers, waveform player |
| `static/audio.js`, `static/mesh.js`, `static/video.js` | Audio, 3D and Video workspaces |
| `static/extras.js` | gallery tools, live device stats, OCR and documents in Text mode |
| `static/models.js` | the Model Store tab: downloads, updates and deleting models |
| `static/chat.js` | Chat workspace |
| `static/vendor/` | bundled for offline use: [`<model-viewer>`](https://modelviewer.dev) 3.5.0, [pdf.js](https://mozilla.github.io/pdf.js/) 4.10.38 with its CMaps, [UTIF.js](https://github.com/photopea/UTIF.js) 3.1.0 and pako 1.0.11 (TIFF) |
| `docs/CONNECTING.md` | finding the address and API key; USB notes; troubleshooting |
| `testdata/` | probe and smoke-test scripts used while building it (not in release packages) |
| `.github/workflows/release.yml` | on a `v*` tag: desktop installers for every OS, the source zip and the Docker image, attached to a GitHub release |
| `.github/workflows/rust.yml` | on pull requests and on `main` when code changes: Rust tests, contract tests and document parity on Windows, macOS and Linux; formatting (`cargo fmt`) and lint (clippy, ruff); an accessibility check of the web UI |
| `tools/api_snapshot.py` | snapshots the device's API specs into `docs/api/` and lists what changed after an update |
| `tools/device_watch.py` | checks whether Tiiny fixed the device issues the studio works around (read-only) |
| `tools/release.py` | builds `dist/tiiny-studio-<version>.zip` from the committed tree (`--tag` also tags it) |

## Device APIs (TiinyOS 0.1.35 to 0.1.38, found by probing)

The full reference (every service, port and endpoint, marked tested/spec/docs) is in
[docs/DEVICE-API.md](docs/DEVICE-API.md); `tools/api_snapshot.py` rechecks it after a TiinyOS update.
The calls the studio relies on most:

Gateway on port 80, `Authorization: Bearer <API key>`:

| call | notes |
|---|---|
| `POST /v1/images/generations` | `model`, `prompt`, `n`, `size` (`WxH`), `negative_prompt`, `seed`, `steps`, `guidance_scale` (`cfg_scale` also accepted; `true_cfg_scale` is ignored), `response_format`, and `image` (base64/data URI) to **edit**, or `images` (an array, up to 10) for several references, with a model whose catalog entry has `supported: ["Image Editing"]`. `/v1/images/edits` and `/variations` don't exist. `n` above 1 fails ("batch_size other than 1 is not supported"), so the studio makes one request per image with consecutive seeds. |
| `POST /v1/chat/completions` | OpenAI format; images as `image_url` data URIs for models whose `input` includes `Image`. Disable thinking with `chat_template_kwargs: {"enable_thinking": false}` (gpt-oss rejects it; use `reasoning_effort`). |
| `POST /v1/audio/speech` | Voice clone: `model`, `input`, `ref_audio` (base64 WAV), `ref_text` (both required), `language`, `instruct`, `response_format` `wav`/`pcm`/`mp3`. The Base model only clones. |
| `POST /v1/audio/transcriptions` | Multipart `model`, `file`, `language`; `json`/`text` only. Returns nothing for 48 kHz stereo song mixes, so the studio resamples to 16 kHz mono. |
| `/v1/3d/*?model=<id>` | Proxy to the 3D model's container (`/v1/3d/tasks` → its `/v1/tasks`). Name the model on every call: with two 3D models loaded, an unnamed call goes to either. Each model lists its stages, inputs and params at `/v1/3d/capabilities`; Hunyuan3D-2.1 chains `mesh`, TRELLIS.2-4B chains `shape_artifact` and `geometry_artifact`. Multipart `stage`, `params` (JSON), files (`material_artifact` goes in `material`, `mesh_glb` in `mesh`), or `input_refs` to point at artifacts the device keeps (TRELLIS; they're too big to send back: 200 MB request limit). Poll `GET /v1/3d/tasks/{id}`; TRELLIS returns artifacts by id (`GET …/tasks/{id}/artifacts/{artifact_id}`); cancel `POST …/cancel`. Hunyuan3D (draft): shape ≈ 205 s, texture ≈ 230 s, export ≈ 60 s. TRELLIS.2 (draft, fast): shape ≈ 200 s, simplify ≈ 17 s, texture ≈ 100 s, export ≈ 45 s. |
| `/v1/videos` | Video (MiniMax-H3-Turbo, OpenAI-style): POST `{model, prompt, size, seconds, steps, seed, image}` queues a clip; poll `GET /v1/videos/{id}`, fetch `…/content` (MP4 with sound), `DELETE` to stop or remove it. Only the sizes in `/v1/video/info?model=` (`canvases`) work. 2 s at 832x480, 4 steps ≈ 435 s; 5 s at 1344x768, 4 steps ≈ 32 min. |
| `GET /api/v1/models/?including_downloading=false` | Installed models: `status`, `type`, `input`, `supported`, `npu_usage` (% of NPU), `load_time`, `desc`. |
| `GET /api/v1/models/running` | Running instances with each container's `port`. |
| `GET /api/v1/models/{id}/unload_candidate` | Whether there's room for a model, and what to unload if not. |
| `POST /api/v1/models/{id}/launch` `{"model_id": id}` / `…/stop` | Load (async) / unload. `{id}` is URL-encoded. |

Music has gateway routes since Oct 2026 (`/v1/music/generate[/wav|/preview|/resume]`, `/v1/music/info`,
`/v1/music/sessions`), which work over USB too. The studio sends Foundation-1 loops through
`/v1/music/generate/wav` with its native body, and songs straight to the model's port when it's
reachable (complete song at exact length, separate tracks), else through `/preview` (+ `/resume` for
full-length). Plain `/v1/music/generate` fails for SongGeneration on TiinyOS 0.1.35. The models' own
ports (from `running`; no auth; not exposed over USB):

| model | call |
|---|---|
| Foundation-1 | `POST :port/v1/generate/wav {"prompt", "config": {seconds_total, steps, cfg_scale, seed}}` → WAV. Tag prompts; BPM 100–150; 4/8 bars; an 8 s loop takes ≈ 14 s. |
| SongGeneration-v2 | `POST :port/v1/generate {"config": {caption, lyrics, generation_type: mixed\|bgm, seconds_total, seed, steps, temperature, top_k, top_p, reference_audio_base64}}`. Only `config` is allowed at the top level; multi-line `[verse]`/`[chorus]` lyrics are sung; 30 s takes ≈ 96 s. |

## Keyboard

`Ctrl+Enter` run · `M` models · Image: `←/→` browse · `E` edit this · `V` vary · `R` reuse ·
`C` before/after · `D` download · Audio: `Space` play/pause · paste or drop files anywhere.
`Ctrl+V` goes to the drop zone under the pointer (or the one you last clicked), else the workspace's
main slot, and a toast says where it landed. Image drop zones also have a **Paste** button, handy on a
phone or tablet. Browsers only paste images that way, so for audio use `Ctrl+V`, drag-and-drop or Browse.

## Known device issues

Things on the Tiiny's side (TiinyOS 0.1.35 to 0.1.38) that the studio works around.

- The 3D models' `background` stage fails (BriefNet is missing; Hunyuan3D and TRELLIS.2 alike), so the studio cuts
  the subject out with Qwen-Image first and doesn't offer the stage.
- Up to TiinyOS 0.1.39, GLM-OCR isn't reachable through the gateway (`/v1/ocr` 404, chat 400), so the studio uses its
  own port, which only works over Wi-Fi/LAN. From 0.1.60 the gateway's chat route reads with it on every link.
- Video (MiniMax-H3-Turbo, 0.1.38) is slow: about 7 minutes for 2 seconds at 480p with 4 steps, over 15 at 7. Only a
  start picture works; an end picture (`last_image`) is ignored, so the studio doesn't offer one.
- Supertonic-3 failed through the gateway on TiinyOS 0.1.38 ("The upstream TTS model failed"); it works from 0.1.39.
- Up to TiinyOS 0.1.39, MOSS-TTS-Nano, OmniVoice, VoxCPM2, Qwen3-TTS CustomVoice and VibeVoice-Realtime often fail or
  leave out a sentence through the gateway (fixed in 0.1.60). On those versions the studio speaks through a voice
  model's own port whenever the connection reaches it (Wi-Fi/LAN), so this only affects USB, where the Speak panel
  warns and Kokoro-82M or Supertonic-3 are the reliable choices.
- PP-DocLayoutV3 has no gateway route and its reading order is wrong even on a simple page, so Text mode doesn't
  use it.
- The device can't list 3D tasks, so a 3D build cut short (the studio closed mid-build) can't be recovered. Videos,
  songs and loops can.
- MiniMax-H3-Turbo has no model icon (0.1.38), so the studio shows a plain placeholder tile for it.
- After a restart the Tiiny answers every request with 502 until it's unlocked: open the TiinyOS app once, or run
  `tiiny login` with the Tiiny CLI. The studio says the Tiiny is locked (not "can't reach") and notices the unlock by itself.

`python tools/device_watch.py` checks which of these are still there (before each release, and after a TiinyOS update).

## Status

Version 0.7.4 (see [CHANGELOG.md](CHANGELOG.md)). An unofficial community project, not affiliated with
Tiiny. Tested against TiinyOS 0.1.35 to 0.1.62; device APIs may change with firmware updates
(`python tools/api_snapshot.py --check` shows what changed).

## License

Copyright 2026 [Zolon Farsane](https://github.com/thezolon). Licensed under the
[Apache License 2.0](LICENSE).

If you redistribute Tiiny Studio or a modified version, keep the [`NOTICE`](NOTICE) file with it
(Apache-2.0 §4d). It credits the original author and the bundled third-party code.
