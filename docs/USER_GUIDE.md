# AI Music Video Creator v2.2 — User guide

This guide covers a complete local production workflow, from an existing music file to an assembled music video. The tool is designed for local ComfyUI with MiniMax H3 REF2VA; it does not generate or download songs.

## Contents

1. [Architecture and workflow files](#1-architecture-and-workflow-files)
2. [Requirements](#2-requirements)
3. [Installation](#3-installation)
4. [Upgrade from v2.0 or v2.1](#4-upgrade-from-v20-or-v21)
5. [Configure a project](#5-configure-a-project)
6. [Models and environment check](#6-models-and-environment-check)
7. [Character library](#7-character-library)
8. [Timeline and storyboard](#8-timeline-and-storyboard)
9. [Stage 5 rendering and review](#9-stage-5-rendering-and-review)
10. [Stage 6 HQ](#10-stage-6-hq)
11. [Final assembly](#11-final-assembly)
12. [Manual ComfyUI workflows](#12-manual-comfyui-workflows)
13. [Troubleshooting](#13-troubleshooting)
14. [Project files, backups and sharing](#14-project-files-backups-and-sharing)
15. [Validation and limitations](#15-validation-and-limitations)

## 1. Architecture and workflow files

The application is a Python desktop orchestrator. It splits the master track into scene-length segments, builds ComfyUI API graphs, queues one render at a time, saves the output and manages take approval. A local language model can assist with storyboarding; it never creates the video itself.

| Operation | How it is implemented | Required? |
| --- | --- | --- |
| Character/location sheet generation | H3 image API graph | Optional; import your own reference images instead |
| First-frame generation | H3 image API graph | Optional |
| Stage 5 | H3 REF2VA conditioning + audio drive + turbo sampling + video decode | Yes, for automatic shot generation |
| Stage 6 | Encode approved Stage 5 video + learned latent upscale + refinement | Optional |
| Assembly | FFmpeg, with the original master track | Yes, for the final MP4 |

The original, full H3 Ultimate Workflow has multiple alternative stages, examples, switches, shared Set/Get routing and draft/final branches. It does **not** have to be open in ComfyUI for the application. The Python code creates its own API graph for each operation. Stage numbering follows the source workflow for familiarity.

The compact editable Stage 5 workflow contains **16 nodes and 19 direct links** with one reference image and no first frame. The main chain is H3 video loading, text encoder, video and audio VAE, reference-to-video conditioning, turbo LoRA, audio drive, sampler and video output. Additional references and an optional first frame are added only when needed during shot export. The optional Stage 6 template contains **21 nodes and 26 links**. The image workflows are generated as API graphs, not included as separate UI templates.

Neither compact template includes model weights, sample media, the large full workflow, Set/Get nodes or group bypass switches. They are for manual testing or editable export; **the automated application does not depend on loading a workflow in the browser**.

## 2. Requirements

### Hardware and software

- Windows 11, 64-bit. Windows 10 and other operating systems are not supported by this installation package.
- A supported GPU capable of running the selected local H3 model and compatible nodes. Model format, resolution, clip length, offloading and available GPU/system RAM all affect whether a render succeeds. Start with a low-resolution short shot; no minimum VRAM or rendering time is guaranteed.
- Working ComfyUI with a local HTTP endpoint and a folder containing `input` and `output`.
- Python 3.14 (64-bit) with Tkinter, installed independently of ComfyUI. The app creates its own isolated Python 3.14 environment. No earlier AMVC version is required.
- FFmpeg + ffprobe on PATH. The final assembly uses libx264, AAC and, when subtitles are enabled, libass.
- Optional local Ollama or LM Studio, plus an installed model that can return structured JSON.
- Optional faster-whisper and its dependencies. The first transcription may download the model if it is not already cached.

### ComfyUI custom nodes

Install compatible versions of the H3 node ecosystem before using the app. The names below are the exact class identifiers expected by the supplied graphs. The original source includes these integrations:

- [comfyui-vrgamedevgirl](https://github.com/vrgamegirl19/comfyui-vrgamedevgirl): H3 reference, audio-drive and latent-upscale nodes.
- [ComfyUI-KJNodes](https://github.com/kijai/ComfyUI-KJNodes): `DiffusionModelLoaderKJ`.
- [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite): `VHS_VideoCombine`, `VHS_LoadVideo`.
- ComfyUI core H3 support, model loaders, VAE and sampling nodes.
- A compatible sampling implementation exposing `res_multistep` (video) and `lcm` (optional image generation). Use the compatible node setup that already works with your H3 models.

No additional rgthree Group Bypasser or Set/Get extension is required by the compact graphs themselves. Custom node versions may have transitive requirements; follow their maintainers' installation instructions.

Exact classes used by Stage 5:

```text
CLIPLoader
DiffusionModelLoaderKJ
VAELoader
LoadAudio
LoadImage
VRGDG_MiniMaxH3ImageReferenceToVideo
VRGDG_MiniMaxH3AudioDrive
LoraLoaderModelOnly
BasicGuider
BasicScheduler
RandomNoise
KSamplerSelect
SamplerCustomAdvanced
VAEDecode
VHS_VideoCombine
```

Optional Stage 6 additionally uses `VHS_LoadVideo`, `VAEEncode`, `VRGDG_MiniMaxH3LatentUpscaleModelLoader`, `VRGDG_MiniMaxH3LearnedLatentUpscale` and `VRGDG_MiniMaxH3ReplaceUpscaledVideoLatent`.

Optional image generation additionally uses `UNETLoader`, `MiniMaxH3ImageConditioning`, `ConditioningZeroOut`, `KSampler` and `SaveImage`.

## 3. Installation

### Standalone Windows 11 installation (Python 3.14)

1. Install **64-bit Python 3.14** with Tkinter and the Python launcher (or add Python to PATH). Install FFmpeg and ffprobe separately. Check each command in PowerShell:

   ```powershell
   py -3.14 --version
   ffmpeg -version
   ffprobe -version
   ```

   If the launcher is unavailable, the setup also accepts `python` on PATH, provided it is exactly 64-bit Python 3.14 with Tkinter.

2. Extract the application ZIP or clone its repository into a new directory. You do not need to install or download any earlier release.

3. Open PowerShell in the folder and run:

   ```powershell
   .\start.bat
   ```

   The launcher invokes setup automatically. On the first run it creates its own `.venv` using Python 3.14, checks Tkinter and pip, and reports missing FFmpeg/ffprobe commands. Subsequent runs validate the existing environment. It never uses an environment from another version of the app or from ComfyUI.

   To prepare the environment without starting the app, run `.\setup.bat`.

4. Optional: to use **Whisper lyrics**, close the app and run:

   ```powershell
   .\install_whisper.bat
   ```

   This installs the optional dependencies defined in `requirements-whisper.txt` into the application's own `.venv`, then checks that faster-whisper and NumPy can be imported. The first transcription may download the chosen model if it is not cached. FFmpeg-based decoding is used rather than the older PyAV decoding path. If native Python 3.14 dependencies cannot be installed on your machine, you can still use the core app and import word timestamps or plan scenes manually.

5. Start your local ComfyUI server, then launch the app again with `.\start.bat`. Configure its folder and API URL inside the app.

### Existing or incompatible virtual environment

The installer does not silently delete or overwrite a pre-existing `.venv`. If it reports that the folder is incomplete or uses the wrong Python version, close the app, rename `.venv` to an unused backup name, and run `.\setup.bat` again. The new environment is independent of every older AMVC release. Do not copy the ComfyUI or old AMVC virtual environment into the new installation.

The core app uses standard Python libraries and Tkinter. ComfyUI, custom nodes, model weights, FFmpeg and optional local LLM services must be installed/configured separately. The application has no Windows 10, macOS or Linux desktop installer.

## 4. Upgrade from v2.0 or v2.1

Extract v2.2 into a new folder. Do not overwrite or delete your old application or project directories. Close the older app and open the existing project JSON using **Open project**.

When a v2.0, v2.1 or v2.1.1 project is opened, v2.2 creates a timestamped JSON backup in the same project folder before writing the upgraded project format. The old active takes, take history, approvals, source audio, scene timing and references are preserved. Do not run two app versions against the same project file at once. If you want to go back, open the dated backup in the old application.

Projects retain paths to the original files. Keep the existing project directory and its media in place; copying only the project JSON to another folder or computer will not necessarily resolve its paths. Use a new project if you change the master music after generating a timeline.

## 5. Configure a project

Choose **New project** and select an empty directory outside the application repository. The app creates `project.json` there.

### Tab 1 — Project

| Setting | Meaning |
| --- | --- |
| Master audio | The original authorized music file for the final video |
| Optional vocal track | An isolated vocal stem, if available; same timing and almost the same duration as the master |
| ComfyUI folder | Installation's actual directory containing input and output |
| ComfyUI API | Local ComfyUI HTTP URL, normally `http://127.0.0.1:8188` |
| Storyboard LLM | Ollama or LM Studio, optional |
| LLM base URL | Local loopback address, e.g. Ollama `http://127.0.0.1:11434`; LM Studio uses its configured local server URL |
| Local model name | Select an installed LLM after **Fetch LLM models** |
| Whisper | Transcription model, e.g. large-v3, medium, small or base |
| Language | Auto-detect or select supported language |
| Whisper device | CPU or CUDA. CPU avoids competing with H3 for VRAM; CUDA requires a working compatible environment |
| Target shot duration | Desired timeline interval, 1–7.25 seconds; actual cuts may differ |
| Unload Ollama model after storyboard | Requests `keep_alive=0` for the selected Ollama model after completing the LLM task |
| Character 1 / Character 2 | Default visual identity references (Picture 1 and Picture 2) |
| Location / Prop | Optional additional reference images |
| Width / Height | 768×448 for testing or 1280×704 for a Stage 6-compatible take |
| Sage attention | Select an option supported by the installed loader; default disabled |
| Dynamic inputs | Dotted or nested input shape; depends on the H3 node API version, default dotted |
| Auto start frame per scene | Generate a first frame when one is absent; requires optional H3 image models and more render time |
| Character/location description | Prompts for generating reference sheets |
| Creative brief | Overall story, visual style, character roles and continuity |

The app expects loopback addresses (`127.0.0.1`, `localhost` or `::1`). The ComfyUI input/output folders must be accessible locally. It is not designed for remote servers or public exposure.

Click **Save** after changing settings.

## 6. Models and environment check

In **Tab 4 — Models**, click **Fetch ComfyUI models**. The app queries the running ComfyUI server's loader lists and resolves uniquely matching basenames, including subdirectories. Select the exact variants compatible with your H3 node installation. Different versions, quantizations and model types are not interchangeable just because they appear in the same dropdown. Save your selections.

### Default model names

These names describe the configuration from which the app was built. They are not download links or a compatibility guarantee. You must obtain models from authorized sources and comply with their individual licenses/usage terms and any applicable regional access conditions.

| Role | Feature | Configured default filename |
| --- | --- | --- |
| Video diffusion | Stage 5/6 | `Minimax-h3_Singularity_ref2va_v3_int8.safetensors` |
| Text encoder | Stage 5/6 and image | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` |
| Video VAE | Stage 5/6 | `minimax_h3_video_vae_fp16.safetensors` |
| Audio VAE | Stage 5/6 | `minimax_h3_audio_vae_fp32.safetensors` |
| Video LoRA | Stage 5/6 | `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors` |
| Latent upscaler | Stage 6 only | `minimax_h3_latent_upscaler_3d_bf16.safetensors` |
| Image diffusion | Reference image/start-frame generation | `minimax_h3_image_pruned_int8_convrot.safetensors` |
| Image VAE | Reference image generation | `minimax_h3_image_vae_fp16.safetensors` |
| Image Enhancer LoRA | Reference image generation | `minimaxh3_image_Enhancer_20.safetensors` |
| Image style LoRA | Reference image generation | `Seedreamstyle_H3_Resume_6K.safetensors` |

For Stage 5 only, the first five roles are required. The image model and image LoRAs are not required when you supply existing character sheets and start frames. The latent upscaler is not required for Stage 5. Models remain in ComfyUI's model directories; no copies are needed in the application folder. Use the directories and loader lists specified by your installed node packs, including any custom folder configured for the latent upscaler.

In **Project**, click **Check FFmpeg / ComfyUI**. The app checks FFmpeg, queries ComfyUI, validates the core Stage 5 node names and resolves its model selections. It separately reports the readiness of optional image/HQ features. It does not run inference or prove that a node or model combination is compatible.

## 7. Character library

A character sheet should show consistent appearance (face, hairstyle, clothing, accessories) across several views. You can produce sheets elsewhere or use **Generate character** with a compatible optional H3 image setup. Supply location and prop sheets only if they benefit the scene.

Under **Tab 5 — Character library**:

1. Click **New set**.
2. Give the set a name, for example `Young` or `Adult`.
3. Set Character 1, optional Character 2, optional location and prop.
4. Add a description to help the storyboard LLM select suitable references.
5. Click **Save reference set**.
6. Repeat for other visual identities, ages or locations.

The first character is always **Picture 1**, the second (if supplied) **Picture 2**. The optional location and prop are assigned subsequent picture numbers in the order they are provided. If a reference is omitted, the later images shift. A start frame is a separate conditioning image, not a numbered character reference.

In the scene editor, **Set** selects the reference set used for that scene. **Project default** uses tab 1's references. Set names are local to the project. For a bulk change, check scenes, select the desired set and click **Assign**. If an active take already exists, choose whether to retain it for review/assembly or archive it and require a new render. The image cannot change in a completed take simply by assigning a different reference set.

## 8. Timeline and storyboard

### Obtain word timings

Under **Storyboard & shots**:

- Click **1. Whisper lyrics** to transcribe the master or optional aligned vocal track locally.
- Alternatively click **Import lyrics JSON** to import a JSON array with chronological word timestamps (in seconds):

  ```json
  [
    {"start": 0.10, "end": 0.58, "word": "Hello"},
    {"start": 0.64, "end": 1.10, "word": "world"}
  ]
  ```

  This is a format example, not song lyrics. Use your own corrected timing data.

Whisper can misrecognize singing, especially with instrument-heavy mixes, long held notes or backing vocals. Check the exported `lyrics_words.json` and correct the timing if necessary. Import does not automatically rebuild an existing timeline. If you skip transcription, use manual scene modes and prompts and do not enable karaoke.

### Build a timeline

Click **2. Create timeline**. The app aims for the configured shot duration, uses word-end timings near desired cuts, represents the timeline using 24 fps frame indices, and keeps the intervals consecutive. MiniMax H3 uses legal frame counts of `5 + 17 × n`; generated clips are padded to such a length and trimmed at assembly. The provided model recipe uses 24 fps. For instance, 73 frames is about 3.04 seconds. A target duration is not a guarantee of every shot's exact displayed duration.

Scenes containing transcribed words start as `sing`; other scenes start as `broll`. With no timestamps they default to `sing`, so set the desired type yourself. Rebuilding an existing timeline replaces all scene records; the app asks for confirmation and backs up the old JSON. Avoid rebuilding after investing in renders.

### Optional LLM storyboard

Set up Ollama or LM Studio in the Project tab and fetch locally installed model names. Select a model which reliably follows JSON instructions. Write a creative brief, then click **3. LLM storyboard**. It receives scene identifiers, timings, words, creative brief and reference-set descriptions, and proposes prompts, scene types, reference sets and performer assignments. It does not change the audio or time intervals. The app processes scenes in blocks and saves the result. Inspect the prompts before rendering. The LLM stage is limited to before rendering, so you do not accidentally replace a working storyboard.

Example creative brief:

> A cinematic video about two lifelong friends. Alternate performance close-ups of the lead character with narrative flashbacks. Keep identities, costumes and locations consistent; use warm daylight for memories and cooler evening light for present scenes. No on-screen text. Only the lead character sings.

## 9. Stage 5 rendering and review

### Choose the scene type

- `sing`: Audio drive receives the precise corresponding audio segment from the vocal track (if configured) or the master. The model receives an instruction to synchronize the selected singer's lips with the actual audio. **Singer** is Picture 1 or Picture 2. The other visible characters should not sing. Picture 2 requires Character 2 to be present in the chosen set.
- `broll`: The app provides a silent WAV of the correct length and adds a no-singing/no-speaking instruction. The song is still present in the final music video. This prevents a narrative scene from being forced to lip-sync to the master, but generated movements are not guaranteed.

Use medium shots/close-ups with a visible mouth for performance. Explicitly describe who sings, who is silent and which reference corresponds to each character. For narrative shots, describe action and camera movement rather than dialogue. Avoid contradictory directions. H3 may still drift in identity, make visual artifacts or produce inaccurate lip movements; inspect and regenerate takes as needed.

### Edit one scene

Select a row (highlighted in the table). Adjust type, seed, reference set, singer, optional start frame and creative prompt. Click **Save scene**. Editing the settings of an active take archives that prior take and marks the scene for a new render. The original video file is retained.

**Render selected (Stage 5)** renders the highlighted scene only. If you changed the prompt in the editor, this button asks to save the scene before rendering.

### Batch render

Selection and checkboxes are deliberately separate:

| Control | Action |
| --- | --- |
| Check all / Clear checks | Set or clear all checkboxes |
| Check missing | Check scenes with no active take |
| Check review / rejected | Check unapproved active takes |
| Render checked (Stage 5) | Render every checked scene, including existing takes, sequentially |
| Render missing (Stage 5) | Render all scenes without an active take |
| Render selected (Stage 5) | Render only the highlighted row |
| Approve checked | Approve every checked current take after explicit confirmation |

1. Save any edited scene before starting a batch.
2. Check the desired rows by clicking their checkboxes (or press Space on the selected row).
3. Click **Render checked (Stage 5)**, verify the scene IDs in the confirmation dialog, and confirm.
4. The app connects to ComfyUI and processes the confirmed scenes in timeline order, one at a time.
5. The status shows Queued, Rendering, Review or Render failed. The current take column shows the active MP4 filename. The live elapsed time includes preparation, queue time and rendering.
6. A successful render replaces the active take with a new take and archives the prior take. It does not add a new timeline row.
7. To stop gracefully, click **Stop after current shot**. The active GPU job continues; no additional shot will be submitted once that shot completes.
8. A failure stops the batch. Completed takes are already saved; a failed retry does not remove its prior active take.

The model cache is managed by ComfyUI, not by the desktop controller. The app reuses a ComfyUI API client inside a batch, but the GPU may still load/offload weights between jobs.

### Review and approve

- **View Stage 5** opens the current Stage 5 clip with the operating system's video player.
- **Approve selected** or **Reject selected** immediately saves the decision; no extra click on Save scene is required.
- To regenerate checked rejected clips, choose **Check review / rejected**, adjust the checks, and render checked.
- **New seed on retry** defaults to on. When a previous take exists, a retry uses a different seed. Disable it if you want to keep the current seed while testing changes. Model and sampler behavior may still be nondeterministic.
- **Take history** shows the current take and archived older versions. Preview them or restore a compatible Stage 5 take; a restored take needs review. Legacy unlinked files without render metadata cannot reliably undergo HQ refinement.

## 10. Stage 6 HQ

Stage 6 is an optional refinement of a successful 1280×704 Stage 5 take. It encodes the approved video back to latent space, upscales the video latent by 1.5×, rejoins the audio-driven latent and runs four refinement steps at denoise 0.30. It produces 1920×1056 video, not a different new scene. Quality and exact identity preservation are not guaranteed.

1. Choose 1280×704 before generating Stage 5.
2. Approve a Stage 5 take.
3. Click **Stage 6 HQ (selected)** or use **HQ batch (checked)** on compatible checked scenes. **HQ batch (all eligible)** generates missing HQ takes for eligible approved shots.
4. Click **View Stage 6** to preview it, then approve/reject it separately.
5. **Use Stage 5 instead of HQ** removes the HQ take from the active selection without deleting the archived file.

Stage 6 requires the original render snapshot (prompt, audio, references, optional start frame and model choices), the original staged inputs in ComfyUI and the compatible upscaler. For v2.0 takes the application can recover model choices from the saved API graph when available. Otherwise, re-render Stage 5 first. A 768×448 take is not eligible for Stage 6 in this tool.

## 11. Final assembly

Go to **Tab 3 — Assembly**. Choose whether to prefer Stage 6 and whether to burn karaoke subtitles into the output. Click **Build final MP4**.

- All actually used takes must exist and be approved.
- If the HQ option is enabled and an HQ take exists but is not approved, assembly stops rather than quietly replacing it. Approve that HQ take or use Stage 5 instead.
- FFmpeg normalizes video to 1920×1080 at 24 fps, preserves aspect ratio with letterboxing, trims each padded video to the exact timeline interval, joins the clips and uses **one continuous original master track** as the audio source, encoded to AAC.
- Individual clip audio is not concatenated into the final soundtrack. B-roll remains accompanied by the master track in the finished video.
- Karaoke timing comes from the corrected Whisper word timestamps. Karaoke is optional; the application can also export an ASS subtitle file separately.

Outputs in your project folder: `music_video.mp4`, `music_video_karaoke.mp4` (if enabled) and `karaoke.ass` (if created).

## 12. Manual ComfyUI workflows

### Standalone minimal Stage 5

Load `workflows/AI_Music_Video_Creator_v2.2.json` into ComfyUI. The template is a compact independent Stage 5 graph, not the full Ultimate Workflow.

1. Replace the placeholder `reference_sheet.png` with your own reference image in **Reference image / Picture 1**.
2. Replace `source_audio.wav` in the LoadAudio node with your own shot-length WAV (or a silent WAV for B-roll). For 73 frames at 24 fps the target audio length is approximately 3.04 seconds.
3. Choose the correct installed H3 loader files, including the exact subfolder names if needed.
4. Set the prompt, width, height and legal frame length on the reference-to-video node.
5. Set the seed on RandomNoise and queue the graph. The output is an MP4 with the supplied audio. The standalone graph does not split a full song or perform final assembly.

For multiple references, use the application's export function so it writes the correct direct links for all images, or add LoadImage nodes and connect to the dynamic reference sockets in picture order. Optional first/last-frame sockets are part of the node definition; the app supports an optional start frame.

### Manual export and import for a timeline scene

1. Select the scene, save changes and ensure the references and audio are configured.
2. Click **Export shot (API/UI)**. The application stages the required files in ComfyUI/input, builds the API JSON and a compact editable UI JSON in the project's `graphs` folder. This requires a reachable ComfyUI instance for model resolution; it does not submit a render. If Auto start frame is enabled, first generate the start frame or disable it.
3. Load the file ending in `_UI.json` into the ComfyUI frontend. The API JSON is intended for the HTTP API, not normal drag-and-drop as a visual workflow.
4. Verify models, files and inputs and queue. If you change resolution or duration, the result must still match the app's prepared snapshot to be imported.
5. In the app, click **Import manual take**, choose the resulting MP4 and review it. The app checks resolution, frame count (when provided by ffprobe) and duration; imported takes are not automatically approved. If you manually changed prompt or model settings, the stored snapshot still represents the exported job, so do not assume it faithfully records your manual edits for later Stage 6.

### Standalone Stage 6

Open `workflows/Stage_6_HQ.json`. Set the approved 1280×704 MP4, original shot-length audio, matching references, original prompt and appropriate seed. Choose the same compatible H3 models and the learned latent upscaler. The graph derives frame count from the loaded take. This template is for manual testing; normal application-driven Stage 6 is preferred because it uses the stored snapshot.

## 13. Troubleshooting

| Symptom | Action |
| --- | --- |
| Python script not found in PowerShell | Use `.\start.bat` from the app directory |
| Python version/virtual environment error | Install 64-bit Python 3.14; rename an incompatible or incomplete .venv to a backup name, then run setup.bat |
| Whisper installation fails | Check the pip output and Python 3.14 native wheel availability. The core app works without optional Whisper; import word timings or use manual prompts |
| ComfyUI not reachable | Start the server and verify its local loopback URL and input/output directory |
| Model not available | Refresh **Models**, select the correct full loader name and restart ComfyUI after installing models |
| Missing node | Install the appropriate compatible node pack; see the exact class in Activity |
| A model appears but does not work | Check quantization, H3 model family, VAE/encoder/LoRA and runtime compatibility; test one short scene |
| GPU memory pressure or slow render | Reduce scene length and resolution; disable optional start frames; avoid other GPU workloads; let Ollama unload after planning |
| Incorrect or weak lip-sync | Use a visible face, aligned vocal stem and unambiguous singer assignment; verify actual shot audio; retry |
| Inconsistent characters | Use consistent character sheets and descriptions, correct reference set, optional start frame, and review/regen |
| Whisper `metadata_errors` | The app decodes audio through FFmpeg into float32 PCM before invoking Whisper, avoiding that PyAV argument path; update optional dependencies if needed |
| Render only one scene | Use **Render checked (Stage 5)**, not **Render selected (Stage 5)** |
| Batch appears stalled | Check Activity, per-row status, current take filename, ComfyUI server console and `batch_render.log` |
| Video generated in ComfyUI but not shown in app | Check the reported prompt ID, output file mapping, saved take filename and validation errors. The app must be able to read ComfyUI/output. Send a redacted diagnostic log if requesting help |
| Montage asks for approval | Review and approve every selected-quality take, or switch off HQ if you intend to use approved Stage 5 |
| Stage 6 unavailable | Approve a 1280×704 Stage 5 take and keep its original staged inputs/models; ensure the optional upscaler exists |

A batch log is created in the project directory once a confirmed batch starts. Each submitted ComfyUI prompt also has a `.job.json` record with its prompt ID beside the API graph. The API polling timeout does not cancel a running ComfyUI job.

## 14. Project files, backups and sharing

```text
my-video-project/
  project.json
  lyrics_words.json
  batch_render.log
  assets/          generated character/location sheets and start frames
  audio/           per-shot WAV files
  graphs/          API graphs, UI exports and prompt ID records
  takes/           individual Stage 5 / Stage 6 MP4 files and prior takes
  montage/         intermediate normalized shots
  karaoke.ass
  music_video.mp4
  music_video_karaoke.mp4
```

Folders are created as needed. Keep `project.json`, any backups and referenced media intact. Some of the H3 inputs are content-addressed copies in ComfyUI/input/amvc2; preserve those while working on a project if you want Stage 6 to use the original render inputs.

Projects, staged audio, screenshots, logs and generated videos are potentially private. Keep personal projects outside the repository; the included ignore list also excludes common generated paths. Do not publish a project's audio, references, credentials, file paths or logs inadvertently. Do not share model weights or third-party files without checking their distribution terms.

## 15. Validation and limitations

The development test suite verifies core behavior including graph references, widget values, timeline coverage, project upgrades, checkbox batch processing, review/history and FFmpeg montage using simulated ComfyUI HTTP calls. It does not run actual MiniMax H3 weights, download models, validate GPU performance, exercise a real Windows GUI, execute the compact graphs in a live ComfyUI frontend, or execute Windows batch scripts under Python 3.14. A clean Windows 11 installation and optional Python 3.14 package compatibility require testing on the target machine. Start with a single short take and inspect the server console before a large batch. The exact node/model combinations you have installed determine whether rendering works.

Reference consistency, natural motion and accurate singing lip-sync are model limitations as well as workflow choices. The app makes iteration and review easier; it cannot guarantee perfect results. 
