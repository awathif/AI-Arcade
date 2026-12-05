# AI Arcade player edition

Download one installer from your repository's **Releases** page.

| Computer | Installer |
| --- | --- |
| Windows 10 or 11, x64 | AI-Arcade-Setup-Windows-x64.exe |
| Ubuntu 24.04 Desktop, amd64 | AI-Arcade-Linux-amd64.deb |

On Windows, double-click the EXE and choose **Open AI Arcade** at the end, or open it from Start. On Ubuntu, double-click the DEB, install it in your software installer, and open **AI Arcade** from Applications. Both installers bundle the runtimes and games. You need a browser and an internet connection for the cloud model.

## First run

1. The launcher opens setup in your browser. Choose OpenAI, Google Gemini, or an OpenAI-compatible service. Enter its exact model name and API key. For a compatible service also enter its HTTPS API base URL.
2. Select **Test key**. This sends one small request to your chosen provider and checks that the selected model responds. If the test passes, select **Save and open arcade**.
3. Create a local arcade account and pick a game. Close the launcher window to stop the local services. To change providers or replace a key, close the launcher and open **AI Arcade Settings**.

Optional Gmail setup enables password reset. Use a Gmail app password. With the email fields blank, the sign-in screen shows **Password reset is off**.

The settings file and SQLite databases live under **%LOCALAPPDATA%\AI Arcade** on Windows and **$XDG_DATA_HOME/ai-arcade** on Linux, with **~/.local/share/ai-arcade** as the Linux default. The key is stored in the local settings file as plaintext under your OS account. On Linux the launcher creates private permissions for the new directory and file. Only the selected provider receives the key for model requests. Updates preserve the separate player data directory.

## Build and release

The [player release workflow](../.github/workflows/player-release.yml) builds on Windows and Ubuntu runners. Both jobs bundle CPython 3.12 and Node 24, start the staged arcade in practice mode, build and install the package, then repeat the smoke test against the installed files. It uses a disposable database and does not require a model key.

1. Commit and push the project files, including the workflow and the npm lockfile. Keep the developer .env and local databases outside version control.
2. In GitHub, open **Actions → Build player installers → Run workflow**. This builds test artifacts without publishing a release.
3. Download the artifacts from the completed workflow and test the desktop install, first-run key screen, and update behavior on both operating systems.
4. Push a new version tag from the repository. Use a tag that does not already exist.

~~~bash
git tag v0.1.0
git push origin v0.1.0
~~~

The workflow publishes both installers under the tag in **Releases** after both build jobs pass. The Windows installer is unsigned until you configure code signing.

