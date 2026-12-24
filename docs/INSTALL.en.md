# Installing Atro

[繁體中文](INSTALL.md) | English | [Back to the home page](README.en.md)

This guide is for people who have not installed much software before. Follow the steps in order. Installing takes about 10 minutes. The first transcript also downloads a speech model (about 3 to 6 GB), so that part depends on your connection.

**Contents**

1. [Check that your computer can run it](#1-check-that-your-computer-can-run-it)
2. [Download](#2-download)
3. [Install on a Mac](#3-install-on-a-mac)
4. [Windows version (in preparation)](#4-windows-version-in-preparation)
5. [First launch](#5-first-launch)
6. [Your first project](#6-your-first-project)
7. [Common questions](#7-common-questions)
8. [Check the file has not been altered (SHA-256)](#8-check-the-file-has-not-been-altered-sha-256)
9. [Reporting problems](#9-reporting-problems)

## 1. Check that your computer can run it

**Mac**

- macOS 15 or later. Older versions of macOS cannot open Atro, and they show no message about it. To check, click the Apple menu in the top-left corner, then About This Mac.
- An Apple silicon chip (M1 or later). The Chip line in the same window should say Apple M1, M2 and so on. Macs with an Intel processor are not supported.
- At least 15 GB of free disk space, including the speech model. Footage and cache files are extra, so 30 GB or more is better.
- 16 GB of memory or more runs more smoothly.
- An internet connection the first time, to download the speech model. After that, editing and export work offline.

**Windows**: the Windows version is in preparation and cannot be downloaded yet.

## 2. Download

| Your computer | Download this file |
| --- | --- |
| Mac (Apple silicon) | [Atro-allinone-mac-arm64.dmg](https://github.com/PriestN-Code/atro/releases/latest/download/Atro-allinone-mac-arm64.dmg) |

This link always points to the newest release. Older versions and the notes for each release are on [Releases](https://github.com/PriestN-Code/atro/releases).

The installer already contains ffmpeg, mpv and Python. **You do not need to install Homebrew, Python or ffmpeg.**

## 3. Install on a Mac

1. Open your Downloads folder and double-click `Atro-allinone-mac-arm64.dmg`.
2. In the window that opens, drag the Atro icon into the Applications folder.
   - If dragging asks for a password, drag it to the Desktop or Documents instead. It runs fine from there.
3. Double-click Atro in Applications. macOS will block it the first time. Do the steps below once.

### Blocked on first open (Mac)

Atro is not signed with an Apple developer certificate (that costs a yearly fee and we have not bought one yet), so macOS stops it the first time. This does not mean the file is bad. To check that the file has not been altered first, see [section 8](#8-check-the-file-has-not-been-altered-sha-256).

1. Double-click Atro. When the "Atro" Not Opened message appears, click Done. **Do not click Move to Trash.**
2. Open System Settings > Privacy & Security and scroll down to the Security section.
3. Find the line that says Atro was blocked and click Open Anyway.
4. Enter your login password or use Touch ID, then click Open once more.
5. From then on Atro opens normally.

**No Open Anyway button?** It only appears for a short while after Atro is blocked. Go back to step 1, double-click Atro again, then check System Settings right away.

**Still blocked?** (advanced) Open Terminal (in Applications > Utilities), paste this line and press Return:

```
xattr -dr com.apple.quarantine /Applications/Atro.app
```

If you put Atro somewhere else, change the path to match. This only removes the "downloaded from the internet" label that macOS attaches to downloads. It does not change Atro itself.

The same steps are in Atro's menu under Tools > Blocked on first open?.

## 4. Windows version (in preparation)

The Windows version is not public yet. There is no download and no date. It will appear on [Releases](https://github.com/PriestN-Code/atro/releases), and this section will then have the install steps.

## 5. First launch

The first time you open Atro it asks a few questions. The order may differ from the list below. Apart from the start screen, each question is asked only once.

- **Interface language.** Asked on a brand-new install only. Traditional Chinese, English or Japanese. You can change it later under View > Language.
- **Which interface to open.** A start screen appears every time you open Atro. Choose Interview, Video Edit or Subtitles; the first time nothing is preselected, after that your last choice is. For multicam interviews and podcasts, pick Interview. You can switch at any time.

   ![Start screen: Interview, Video Edit and Subtitles cards](images/shot_modes.en.png)

- **The AI assistant in the right panel.** You can connect Claude Code or Codex with your own account. If you do not want to, click Skip for now. **Without AI you can still go from import to export**, including transcripts and automatic camera switching.
   - With Claude Code, Atro asks about AI permissions the first time you use it in each project. Choose Allow and the AI stops asking about each step inside the project folder. Choose Ask me every time and it asks before running commands. You can change this later in the Tools menu.
   - Either way, Atro asks first when a command writes outside the project folder or when it cannot read the command, and it blocks actions it can tell would change your original footage. This lowers the risk but is not a guarantee, so **keep a backup of your original footage**.
   - Use the latest version of Claude Code. Older versions may let an action through when the check itself fails.
- **Whether to report errors to the developer automatically.** Either answer is fine, and you can change it later in the settings.

If a required component is not ready, the Setup Wizard opens on its own. Click Install next to what is missing, or Install all. You can also click Start editing now and finish it later.

### Environment check

Tools > Environment Check… shows what is still missing at any time. **When every required item is green, you can start editing.** Without AI connected, only the right panel is off. That is expected.

### Speech model (about 3 to 6 GB)

The first time you make a transcript, Atro downloads a speech recognition model. This needs an internet connection. The size depends on what you use:

- **Interview transcripts:** about 6 GB (a recognition model of about 4.1 GB plus an alignment model of about 1.8 GB for word timing).
- **Short-video subtitles only:** about 3 GB.

Each is downloaded once. Progress shows in the task area of the top bar.

If you use image recognition (picking shots by looking at the picture), an optional model of about 6 GB more is downloaded the first time you use it.

## 6. Your first project

1. **Put everything from one session in one folder.** The video from every camera, each person's microphone track and the recorder's main mix all go together. You do not need to rename anything.
   - Avoid the Downloads folder and the Desktop. If you clean those up later, the project loses its footage.
2. **Open the folder.** Choose Interview on the start screen, then drag the folder into the empty project. Or choose Project > Open media or project folder… (⌘O) and select the folder.
   - You can also select the video and audio files together and drag them in.
   - If you drag only videos, they are added to the empty project right away, without the confirmation window in the next step.
   - If the current project already has footage, whatever you drag in is added to that project. To start a new project, use the menu.
   - The start screen does not accept files. Choose Interview first, then drag.
3. **Confirm the media mapping.** The Confirm media mapping window opens. Atro has already guessed which file is the wide shot, whose close-up each camera shows, whose microphone each track is and which one is the main mix.
   - Items marked yellow are the ones it is unsure about. Look them over and fix anything that is wrong.
   - Under "After creating, run" you can tick the steps to run automatically, such as sync and transcript. Leave them all unticked to only create the project and run each step yourself later.
4. Click Confirm and create.

Atro then syncs the footage, makes the transcript and switches cameras. Each step's progress shows in the task area of the top bar. When it is done, delete words in the transcript, change cameras on the timeline, and export an MP4 or hand the edit to your editing app.

![The Atro interview editor: multicam monitor at top left, transcript on the right, multicam timeline below](images/shot_edit.en.png)

*The footage is synthetic, made with the app's built-in test fixture. It is in Mandarin, so the transcript is in Chinese.*

## 7. Common questions

**I downloaded it and nothing happens when I open it.**
On a Mac, check that you have macOS 15 or later and an Apple silicon chip (see section 1).

**My Mac keeps saying Atro cannot be opened.**
Follow [Blocked on first open](#blocked-on-first-open-mac) in section 3. If the button does not appear, use the "Still blocked?" step.

**Do I need to install Homebrew, Python or ffmpeg first?**
No, the installer already contains them.

**Do I have to connect Claude or Codex?**
No. Transcripts, automatic camera switching and export all work without AI. Only the right-panel chat, subtitle translation and MCP need it.

**The transcript keeps downloading and is slow.**
The first run downloads a speech model (about 3 to 6 GB) and needs access to Hugging Face. The downloaded model is reused, so the next time is fast.

**I am running out of disk space.**
The app and speech model need about 15 GB. Footage and cache are extra. Multicam 4K footage is large, so keep 30 GB or more free.

**I used the older version called 剪輯指令台.**
On first launch Atro moves your data over by itself. Settings and the project list come along. You do not need to do anything.

**Can I keep a project on a network drive (NAS)?**
Yes, but open the same project on only one computer at a time. Atro cannot tell that another computer has it open, and the two would overwrite each other's changes. Close the project on the first computer before you open it on another.

**How do I update to a new version?**
Help > Check for Updates… tells you whether a newer version exists. If one does, click Download to open the download page; Atro does not download or install anything by itself. You can also get the new installer from [Releases](https://github.com/PriestN-Code/atro/releases) and install it over the old one. Your settings and project list live in Atro's own data folder, not inside the app, so they stay after an install over the old version. Your footage and project folders are not inside the app either, so they are not touched.

## 8. Check the file has not been altered (SHA-256)

Each installer has a SHA-256 value, a long string of letters and numbers that works like a fingerprint for the file. Compute it after downloading. If it matches the published value, you have the same file we released.

The published values are in [DOWNLOAD.md](DOWNLOAD.md) and in the `SHA256SUMS.txt` attached to each release.

**Mac**: open Terminal, paste this line and press Return:

```
shasum -a 256 ~/Downloads/Atro-allinone-mac-arm64.dmg
```

The long string it prints must match the published value **exactly**. If even one character differs, do not open the file. Download it again, and if it still differs, tell us in [Issues](https://github.com/PriestN-Code/atro/issues).

To check everything at once, put the downloads and `SHA256SUMS.txt` in one folder, go to that folder in Terminal and run `shasum -a 256 --ignore-missing -c SHA256SUMS.txt`. Each file you downloaded should show OK; files you did not download are skipped.

## 9. Reporting problems

**From inside Atro (recommended)**

1. Click the bug icon in the top bar.
2. Describe what went wrong and what you expected. If you know how to make it happen again, write that down too.
3. Click Send report.

The window lists what is sent to the developer and what stays on your computer. Your user folder path is masked before anything is sent. Your footage is never sent.

**On GitHub**

Open an issue in [Issues](https://github.com/PriestN-Code/atro/issues) and include:

- Your system (for example macOS 15.2) and your Atro version
- What you did
- What you saw (you can copy and paste error messages)

Please do not attach footage or client material you do not want to make public.
