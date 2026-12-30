# AI Music Video Creator v2.2

**A local, scene-based music video production tool for ComfyUI and MiniMax H3.**

AI Music Video Creator takes an existing audio track and helps you turn it into a music video. Plan the timeline, create or select reference images, generate individual shots with audio-driven lip-sync, review alternative takes, optionally refine selected shots, and assemble a complete MP4. The Python desktop application orchestrates your own local ComfyUI installation; it is not a hosted video-generation service.

Built for experimentation with local AI. Character consistency and singing lip-sync are creative and technical challenges, not guaranteed results.

## What it does

- Import an existing song, with an optional time-aligned isolated vocal track.
- Transcribe words locally using faster-whisper, or import word timestamps.
- Create a frame-accurate timeline and optionally use Ollama or LM Studio to propose scene prompts.
- Use character, location and prop reference sets on individual scenes.
- Generate audio-driven singing shots and silent narrative B-roll with MiniMax H3 REF2VA.
- Render one selected scene or a batch of checked scenes sequentially.
- Review, approve, reject, regenerate and restore takes without deleting the previous files.
- Optionally perform a second, 1.5× latent-upscale/refinement pass (Stage 6 HQ).
- Build a 1920 × 1080, 24 fps music video with the original continuous master audio, optionally including karaoke subtitles.
- Export compact, editable ComfyUI workflows for manual rendering and import the resulting takes.

## How it works

```mermaid
flowchart LR
    A[Existing audio] --> B[Word timestamps and timeline]
    B --> C[Scene prompts and references]
    C --> D[Stage 5: H3 video and audio drive]
    D --> E[Review / approve]
    E --> F{HQ refinement?}
    F -->|Optional| G[Stage 6]
    G --> H[Review / approve HQ]
    F -->|No| I[FFmpeg assembly]
    H --> I
    A --> I
    I --> J[Final MP4]
```

The application builds small API graphs itself. **You do not need to load the large MiniMax H3 Ultimate Workflow in ComfyUI.** A compact, 16-node Stage 5 workflow is included for independent testing and manual shot export. A separate 21-node Stage 6 workflow is included for optional HQ testing.

## Quick start (Windows 11)

### Prerequisites

- A working local ComfyUI installation with a compatible MiniMax H3 REF2VA node setup and models. The ComfyUI server must be running, normally at `http://127.0.0.1:8188`. Use the directory containing its `input` and `output` folders.
- Windows 11 (64-bit) and Python **3.14 (64-bit)** with Tkinter. Previous versions of this application are not required.
- FFmpeg and ffprobe accessible from PATH. FFmpeg must support H.264 encoding (libx264), and libass is required for burnt-in karaoke subtitles.
- Optional: faster-whisper for local transcription; Ollama or LM Studio for local LLM storyboarding.
- A supported GPU and sufficient GPU/RAM capacity for the models you select. The application does not install GPU drivers, ComfyUI, model weights or custom nodes. See the [user guide](docs/USER_GUIDE.md) for node and model requirements.

### Install and run

Download or clone this repository into a new folder. Open PowerShell in that folder and run:

```powershell
.\start.bat
```

On first launch the script creates and validates a private `.venv` using Python 3.14, then opens the app. No v2.0 or v2.1 installation is required; the launcher never uses those versions' environments. For setup without launching, run `.\setup.bat`.

If you want local Whisper transcription, close the app and run:

```powershell
.\install_whisper.bat
```

This installs the optional packages in the same private environment and checks their imports. If the optional package installation fails (for example because a Python 3.14 wheel is unavailable), the core app can still be used with imported word timings or manual prompts. ComfyUI, its custom nodes/models, and FFmpeg are installed separately. Windows 10 and other platforms are outside the installation support target.

### First project

1. Start ComfyUI, then the desktop application.
2. Select **New project**, choose an empty project folder outside the repository, and configure the master audio, ComfyUI folder/API and a character image.
3. In **Models**, click **Fetch ComfyUI models**, verify compatible H3 model selections, and save.
4. Under **Storyboard & shots**, obtain lyrics/word timestamps if desired, then **Create timeline**. Optionally select an installed local LLM and request a storyboard.
5. Edit a scene, choose `sing` or `broll`, and save it.
6. Render a short test with **Render selected (Stage 5)**.
7. For batch rendering, check the desired rows and click **Render checked (Stage 5)**. Review and approve the generated takes.
8. Go to **Assembly** and select **Build final MP4** once the required takes are approved.

**[Read the complete English user guide](docs/USER_GUIDE.md).**

## What's new in v2.2

- English interface, settings, errors, logs and documentation.
- Compact direct-link ComfyUI workflow instead of the large multi-stage UI graph. No frontend-only Set/Get nodes or stage switches.
- Editable UI and API exports for shots with one to four reference images and an optional first frame.
- Separate Stage 5 and Stage 6 manual templates; automatic rendering still uses generated API graphs.
- Retains the v2.1.1 batch diagnostics: queued/active/completed status, current take filename, live elapsed time and persistent batch log.
- Explicit single-scene versus checked-batch rendering buttons.
- Optional image and HQ dependencies are reported separately in the environment check.
- Upgrades existing v2.0 and v2.1 projects with a timestamped backup. Existing takes, snapshots, approvals, and timeline data stay in their project directory.

See [CHANGELOG.md](CHANGELOG.md) for details.

## Files

| File / directory | Purpose |
| --- | --- |
| `app.py` | Tkinter desktop interface |
| `creator.py` | Project storage, local services, render pipeline and FFmpeg assembly |
| `h3_graph.py` | Compact API graph builder and editable workflow exporter |
| [workflows/AI_Music_Video_Creator_v2.2.json](workflows/AI_Music_Video_Creator_v2.2.json) | Standalone Stage 5 workflow |
| [workflows/Stage_6_HQ.json](workflows/Stage_6_HQ.json) | Optional second-pass workflow |
| `setup.bat`, `install_whisper.bat`, `start.bat`, `requirements-whisper.txt` | Standalone Windows 11 / Python 3.14 setup and optional transcription |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Detailed installation, operation and troubleshooting |
| `tests/` | Automated, offline tests with simulated ComfyUI |

## Tests

From the repository folder:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The test suite checks timeline coverage, legal frame counts, workflow links and widget inputs, project migrations, batch selection, stop/failure behavior, take restoration, approval and MP4 assembly against a simulated HTTP ComfyUI server. FFmpeg and ffprobe must be available. The tests do not require model weights, a GPU, a live ComfyUI instance or a desktop display.

Release validation: the automated tests passed in the development environment (Python 3.12 on Linux, using simulated ComfyUI). The Windows 11 / Python 3.14 installer scripts have been reviewed but cannot be executed in this environment; a clean Windows 11 installation and optional package-wheel compatibility still need to be verified on a real machine. The compact GUI workflows have been structurally checked against the generated API graphs, but have not been opened and executed in a real ComfyUI frontend in that environment. Real H3 inference and the Windows GUI must be validated on the target installation. Node APIs, model variants and GPU requirements can differ.

## Privacy and responsible use

Project files, prompts, references, staged input/output and generated clips remain on your local machine in ordinary use. Optional dependency/model installation may contact download services. The app expects local loopback services; it is not a multi-user or internet-facing server. ComfyUI output metadata and diagnostic logs may contain prompts, filenames and file paths. Review and remove private project data before publishing. Use audio and reference material that you are authorized to use and share.

## Credits and licensing

The H3 recipe is based on the user-supplied [MiniMax H3 Ultimate Workflow](https://theaibriefyt.com/workflows/minimax-h3-ultimate-workflow) from The AI Brief, which credits [vrgamegirl19 / comfyui-vrgamedevgirl](https://github.com/vrgamegirl19/comfyui-vrgamedevgirl) for the original recipe and node pack. AI Music Video Creator is an independent integration, not an official MiniMax or ComfyUI product.

No model weights, original full workflow, third-party custom-node source code, sample songs or personal media are included. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). A repository license has not been selected for the application; review the upstream terms and choose an appropriate license for your own code before publishing.

## License

AI Music Video Creator is released under the MIT License.

You are free to use, modify, copy and distribute this
software, including for commercial purposes.

Third-party components, AI models and model weights
remain subject to their respective licenses.
