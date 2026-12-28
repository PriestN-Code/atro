<p align="center">
  <img src="images/logo_source_1024.png" width="104" alt="Atro logo: white scissors on an orange circle">
</p>

<h1 align="center">Atro</h1>

<p align="center">
  An editing assistant for multicam interviews and podcasts. Give it the video and audio from a session.<br>
  Atro syncs them, transcribes the speech and cuts to whoever is talking. You refine it in the text and on the timeline.
</p>

<p align="center">
  <a href="https://github.com/PriestN-Code/atro/releases/latest/download/Atro-allinone-mac-arm64.dmg"><img height="40" alt="Download for Mac" src="https://img.shields.io/badge/-Download%20for%20Mac-C24A1A?style=for-the-badge&logo=apple&logoColor=white&labelColor=C24A1A"></a>
  &nbsp;
  <a href="https://github.com/PriestN-Code/atro/releases/download/v0.7.0-83/Atro-allinone-win-x64.exe"><img height="40" alt="Download for Windows" src="https://img.shields.io/badge/-Download%20for%20Windows-333333?style=for-the-badge&logo=windows&logoColor=white&labelColor=333333"></a>
</p>

<p align="center">
  <sub>Mac 0.7.0-78: macOS 15 or later, Apple silicon　·　Windows 0.7.0-83: Windows 10, 64-bit (not tested on Windows 11 yet)　·　<a href="https://github.com/PriestN-Code/atro/releases">All releases</a>　·　<a href="../README.md">繁體中文</a></sub><br>
  <sub>Free. No login, no watermark, no usage limit. Your footage is processed on your computer.</sub><br>
  <sub>The automatic editing component is free for personal and noncommercial use. For commercial use, such as in-house production at a company or client work, see <a href="../LICENSING.md">Licensing</a>.</sub>
</p>

<p align="center">
  <img src="images/shot_edit.en.png" width="880" alt="The Atro interview editor: multicam monitor at top left, transcript on the right, multicam timeline below">
  <br>
  <sub>The footage is synthetic, made with the app's built-in test fixture. It is in Mandarin, so the transcript is in Chinese.</sub>
</p>

What comes out is an editable edit project, not a flattened video file. Export an MP4, or hand the edit to Final Cut Pro, Premiere Pro (experimental) or DaVinci Resolve.

Atro is in OPEN BETA: the features work, but bugs are still being fixed. This is the first public Windows version, and it has had less testing than the Mac version. For important work, keep a separate copy of your original footage and watch every export yourself.

## Install

1. Download the installer with the buttons above. On a Mac, open the dmg and drag Atro into Applications. On Windows, run the installer and follow the steps.
2. The system blocks Atro the first time because it is not signed with a paid certificate. You do this once. On a Mac, go to System Settings > Privacy & Security and click Open Anyway. On Windows, click More info, then Run anyway.
3. The first transcript downloads the files needed for speech recognition, once.
   - Mac: about 6 GB for interview transcripts, or about 3 GB for short-video subtitles only.
   - Windows: Atro first asks you to accept the license terms. It then downloads the speech components (about 53 MB, plus about 528 MB for optional acceleration if you have an NVIDIA graphics card) and a speech model of about 1.5 GB.

The installer already contains ffmpeg, mpv and Python. You do not need to install them.

**[Full install guide](INSTALL.en.md)**: step-by-step instructions, your first project, common questions and how to check the SHA-256.

## How it works

![Six steps: footage, sync, transcript, auto edit, fine-tune, deliver](images/atro_flow.en.png)

1. **Footage.** Put the video and audio from one session in a single folder. Choose Interview on the start screen, then drag that folder into the empty project, or choose Project > Open media or project folder… (⌘O, or Ctrl+O on Windows) and select it. Atro sorts the files into close-up cameras, a wide camera, each speaker's microphone track and the recorder's main mix. Anything it is unsure about is marked yellow for you to confirm.
2. **Sync.** Atro compares the sound of each camera with the recorder and works out the time offsets. You do not need a clap or a slate.
3. **Transcript.** Speech recognition runs on your computer. Each word is then assigned to a speaker using the level of each speaker's track.
4. **Auto edit.** Atro switches cameras to follow the speaker, removes filler words and restarts, and trims pauses. Run each step on its own or queue several at once.
5. **Fine-tune.** Select words in the transcript to delete or correct them, or change cameras and drag cut points on the timeline. Every action can be undone.
6. **Deliver.** Export an MP4, or send the edit out as Final Cut Pro FCPXML, Premiere Pro XML (experimental, not verified in a real Premiere Pro), OpenTimelineIO or EDL.

## Three modes

Each time you open Atro, a start screen asks which interface to enter (nothing is preselected the first time). You can switch at any time.

![Start screen: Interview, Video Edit and Subtitles cards](images/shot_modes.en.png)

| Mode | Use it for | What it does |
| --- | --- | --- |
| Interview | Long-form multicam with separate audio tracks | Sync, transcript, automatic camera switching, filler-word removal, pause trimming, text-based editing, captions, export |
| Video Edit | Short clips, vertical Reels, landscape videos | Media bin, timeline, title cards, captions, music and voice-over, framing and color, export |
| Subtitles | A video or audio file that is already edited | Drop it in to get captions, fix text and timing, translate, export SRT, or send a proofreading file to someone and import their changes |

<details>
<summary>After the interview: add an intro, title cards and music in Video Edit (sub-projects)</summary>

<br>

Choose "Export to Video Edit" in the export window. Atro carries the edit into a Main Cut sub-project inside the interview project.

- The canvas follows the interview format, usually 16:9. Each camera gets its own video track. The camera currently in use is enabled and the others sit beside it as disabled clips, so you can switch angles later.
- Interview captions come along, with their style and position converted to Video Edit settings.
- Anything you add in Video Edit, such as an intro, title cards or music, leaves the interview project untouched.

An interview project can hold other sub-projects too. For example, you can pick quotes from the transcript and build a vertical Reel. A sub-project is a full Video Edit project. It shares the parent's media, sync results and transcript. The timeline, output format, captions and audio settings are its own.

</details>

## Main features

**Text-based editing.** Drag over words in the transcript to delete, restore or correct them. Deleted words are cut from the timeline at the same time.

**Automatic camera switching.** Atro reads each speaker's track to decide who is talking and cuts to that person's close-up. It goes to the wide shot during crosstalk or silence. The rules and parameters are adjustable, and every clip can still be switched by hand afterwards.

**Audio cut points.** Cuts are placed using audio level only, not the word timestamps from speech recognition, so they do not clip the end of a word. Cut points can be dragged.

**Captions.** Generate captions from the transcript, pick a style, translate them, export SRT, or export a file for outside proofreading.

**Export and handoff.** The same edit can be rendered to MP4 or handed to Final Cut Pro, Premiere Pro or DaVinci Resolve. The Premiere handoff is experimental and **has not been verified in a real Premiere Pro**, so check that it opens and the tracks line up before you rely on it, and please report problems. Atro runs checks at export time and tells you what to fix.

![Export window](images/shot_export.en.png)

**AI assistant panel (optional).** You can connect Claude Code or Codex and give instructions in plain language, such as "rename speaker A to Sam" or "list the places where 'like' is overused". You need your own account. Atro works fully without it, and changes the assistant makes inside a project can be undone in one step.

With Claude Code, Atro checks each action before it runs. Actions it can tell would change, delete or overwrite your original footage are blocked. Commands that write outside the project folder, or that Atro cannot read, need your approval first. **This lowers the risk but does not guarantee that footage is never touched, so keep a backup of your originals.** Codex relies on its own sandbox and does not go through this check. See [SECURITY.md](../.github/SECURITY.md).

**Interface languages.** Traditional Chinese, English and Japanese.

## System requirements

| | Mac | Windows |
| --- | --- | --- |
| Current version | 0.7.0-78 | 0.7.0-83 |
| OS | macOS 15 or later | Windows 10, 64-bit (tested on 22H2). Not tested on Windows 11 yet |
| Processor | Apple silicon (M1 or later). Intel Macs are not supported | Intel or AMD, 64-bit (x64) |
| Memory | 16 GB or more recommended | 16 GB or more recommended |
| Disk | At least 15 GB free, including the speech model. Footage and cache are extra, so 30 GB or more is better | Same |
| Graphics | No discrete GPU needed | An NVIDIA graphics card makes transcripts faster. Without one Atro uses the CPU, which is slower. Not tested yet: computers without an NVIDIA card, the RTX 50 series, and exporting video on the graphics card |

The memory and disk figures are recommendations. Multicam 4K footage takes a lot of memory and disk bandwidth. Atro builds smaller proxy files automatically, uses them while you edit, and uses the originals on export.

## Privacy

Video, audio and transcripts are processed on your computer. Atro does not upload your footage. Only if you connect Claude Code or Codex yourself do your instructions and the project content it reads go to that service, under that service's terms. Update checks, model downloads and the problem reports you agree to send also use the network; the full list is in [PRIVACY.md](PRIVACY.md).

## Reporting problems

- In Atro, click the bug icon in the top bar, describe what happened and click Send report. The window lists what is sent to the developer and what stays on your computer. Your user folder path is masked before anything is sent.
- Or open an [issue](https://github.com/PriestN-Code/atro/issues) and describe your system, what you did and what you saw. Please do not attach footage you do not want to make public.

## Support Atro

Atro is made by one person. It is free, needs no login, adds no watermark and has no usage limit. The automatic editing component is free for personal and noncommercial use. For commercial use, such as in-house production at a company or client work, see [Licensing](../LICENSING.md).

If it helps you, any of these is welcome, and all are optional:

- Star this repository so more people can find it.
- Report problems or ask for features in [Issues](https://github.com/PriestN-Code/atro/issues).
- To support the work with money, use [PayPal](https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q), or [O'Pay](https://p.opay.tw/m32FD) if you are in Taiwan. Every feature and every update works the same whether you pay or not.

## License

Atro is released under the GNU GPL v3. The full text is in [LICENSE](../LICENSE). The automatic-editing algorithms ship as a separate executable, `atro-alg`, under its own terms; see [LICENSING.md](../LICENSING.md).

<details>
<summary>Third-party components in the all-in-one build</summary>

<br>

Each is provided under its own license:

- FFmpeg and mpv: GPL. How to obtain the matching source code is described in [THIRD_PARTY_NOTICES.md](../desktop/build/THIRD_PARTY_NOTICES.md).
- llama.cpp: MIT.
- Speech and image recognition models: downloaded on first use, each with its own license, listed in the same file.
- Fonts: more than fifty bundled font files, mostly SIL OFL 1.1, the rest under their own license files.

See [THIRD_PARTY_NOTICES.md](../desktop/build/THIRD_PARTY_NOTICES.md) for the full list, versions and where the license texts are.

</details>

## For developers

<details>
<summary>Running from source</summary>

<br>

If you would rather not use the installer, or you want to read the code, you can run Atro straight from this repository. **This path takes more work.** You install the tools yourself, and the public source does not include the algorithms for automatic mixing and edit decisions (see [LICENSING.md](../LICENSING.md)). A separate executable, `atro-alg`, handles that part and has to be obtained separately.

### Requirements

| | Mac |
| --- | --- |
| OS | macOS 15 or later, Apple silicon |
| Node.js | 20 or later (Electron ships its own runtime; Node is only used for `npm ci` and `tests/*.js`) |
| Python | 3.10 to 3.13 (3.12 recommended; **do not use 3.14 or later, numpy and friends often have no wheels for it yet**). Homebrew installs 3.14 / 3.15 by default, which does not work: run `brew install python@3.12` first, or let the setup wizard install it (the wizard runs that brew command, so Homebrew must already be installed) |
| ffmpeg / ffprobe | `brew install ffmpeg` |
| mpv (preview monitor) | `brew install mpv` (without it the preview window will not open; everything else still works) |
| atro-alg | see "Getting atro-alg" below |

The `main` branch of this repository is the source of Windows 0.7.0-83. The source of the Mac installer, 0.7.0-78, is at the tag [`v0.7.0-78`](https://github.com/PriestN-Code/atro/tree/v0.7.0-78).

Running from source on Windows has not been written up or fully tested, so these steps cover the Mac only.

### Steps

```bash
git clone https://github.com/PriestN-Code/atro.git
cd atro/desktop
npm ci                      # installs dependencies (about 287 packages)
npx electron .              # Electron (about 130 MB) is downloaded on this first run, not by npm ci
# afterwards the same command just starts Atro; the workspace is the folder above desktop
```

To check that it starts correctly, run `EDITDESK_SELFTEST=quit npx electron .`; seeing `selftest done` means it is fine.

Download sizes: Electron about 130 MB; Python environment about 1.5 GB (about 350 MB download); speech models about 3 to 6 GB (interview transcripts: about 6 GB). The first launch creates one empty project under `projects/` in the repository.

1. After the first launch, "Tools > Environment check..." lists what is missing. The Python packages (numpy, pillow, scipy and so on) and the speech-recognition packages can be installed in one go from "Tools > Setup wizard" into a dedicated virtual environment (Mac: `~/Library/Application Support/Atro/venv`; **your system Python is not touched**). The wizard builds it from a Python 3.10 to 3.13 on your machine; if it finds none, it asks you to run `brew install python@3.12`. Without Homebrew, install it from brew.sh first, or install Python 3.12 from python.org yourself.
2. Put `atro-alg` in place (next section), then check the environment again.
3. Choose Interview on the start screen, then drag your footage folder into the empty project, or choose "Project > Open media or project folder…" and select it. Confirm the media mapping to create the project; from here it works like the installer version. The first transcription downloads speech models (interview transcripts: about 6 GB).

You can also run the interview workflow from the command line, without the window (the project folder is created by the app, or prepared by hand following `knowledge/AI操作指南.md`):

```bash
python3 -I core/run_pipeline.py --project <project folder>      # --list shows each step's status
```

Replace `python3` with the Python of the virtual environment the wizard built (Mac: `~/Library/Application Support/Atro/venv/bin/python`), otherwise packages will be missing.

### Getting atro-alg

`atro-alg` is a closed-source standalone executable under [LICENSE-atro-alg](../LICENSE-atro-alg) (free for personal and non-commercial use, no decompiling). Get it one of two ways:

- **Download from a Release**: on a Mac, take `atro-alg` from [0.7.0-78](https://github.com/PriestN-Code/atro/releases/tag/v0.7.0-78). On Windows, take `atro-alg.exe` from [0.7.0-83](https://github.com/PriestN-Code/atro/releases/tag/v0.7.0-83). On a Mac you may need to clear quarantine and make it executable: `xattr -d com.apple.quarantine atro-alg`, then `chmod +x atro-alg`.
- **Take it from your own installed copy**: if you already installed Atro, it is at `Atro.app/Contents/Resources/alg/atro-alg` on a Mac, or at `resources\alg\atro-alg.exe` in the install folder on Windows. Copy it out.

Atro looks for it in this order and uses the first file that exists:

1. The environment variable `EDITDESK_ALG_BIN=/full/path/atro-alg`
2. The `"alg"` field of `tools.json` (top level, next to `"profiles"`): `"alg": "/full/path/atro-alg"`
3. `rust/target/release/atro-alg` (for developers who have the Rust source; the public repository has no such folder)

The protocol version must match: `atro-alg version` prints JSON whose `"proto"` must equal what the source expects (currently 1, see `knowledge/atro-alg協定.md`). On a mismatch, the automatic features that need atro-alg do not work and there is no fallback; manual editing and exporting are not affected. Download the atro-alg from the same release.

### Common errors

| You see | Cause and fix |
| --- | --- |
| A step says "這一步需要 Atro 演算法元件（atro-alg），目前找不到" (this step needs the Atro algorithm component, atro-alg, which was not found; camera switching, filler words, gap trimming, mixing) | atro-alg is missing or the path is wrong. Manual editing and export are unaffected. Place it as above, confirm in the environment check, then recalculate |
| `ModuleNotFoundError: numpy` / `No module named 'PIL'` | The system Python was used. Use the wizard's virtual environment, or create your own with `python3.12 -m venv`, `pip install numpy pillow scipy huggingface_hub`, and point `profiles.mac.python` in `tools.json` at it |
| The environment check says the Python version is unsuitable | You only have 3.14 or later. Install 3.12 (`brew install python@3.12`) |
| The preview window is black, or "mpv not found" | `brew install mpv` |
| First `npx electron .` hangs downloading Electron | Your network blocks GitHub Releases. Switch networks, or set `ELECTRON_MIRROR` |
| `npm ci` warns that install scripts of koffi / electron-winstaller were not run | npm 11 does not run dependency install scripts by default (allowScripts). koffi ships prebuilt binaries, so the app starts fine and you can ignore it; to run them use `npm ci --foreground-scripts` or allow the two packages in `desktop/.npmrc` |
| macOS says atro-alg is "damaged" or "cannot be opened" | Quarantine attribute: `xattr -dr com.apple.quarantine /path/atro-alg` |
| Transcription keeps downloading and is slow | The first run downloads a speech model (about 3 to 6 GB) and needs access to Hugging Face; downloaded models are reused |

</details>

- Rules: `knowledge/rules.md`; guide for AI assistants: `knowledge/AI操作指南.md`; atro-alg interface: `knowledge/atro-alg協定.md` (all in Traditional Chinese)
- Running, testing and packaging the desktop app: `desktop/README.md`
- Read [`CONTRIBUTING.md`](../.github/CONTRIBUTING.md) before contributing (code PRs are not accepted yet)

---

### Support with PayPal or O'Pay

Scan a QR code with your phone, or click a link.

<table>
  <tr>
    <td align="center"><a href="https://p.opay.tw/m32FD"><img src="images/support_opay_qr.png" width="180" alt="O'Pay QR code"></a><br><a href="https://p.opay.tw/m32FD">O'Pay (Taiwan)</a></td>
    <td align="center"><a href="https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q"><img src="images/support_paypal_qr.png" width="180" alt="PayPal QR code"></a><br><a href="https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q">PayPal (everywhere else)</a></td>
  </tr>
</table>
