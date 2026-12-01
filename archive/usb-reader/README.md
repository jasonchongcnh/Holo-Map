# BDS Antenna Reader

A static Traditional Chinese NMEA dashboard: ESP32 USB serial input, OpenFreeMap/MapLibre map, live position and track, and satellite skyplot. No server or API key is required.

## Publish to GitHub Pages

1. Create a GitHub repository (for example, `Holo-Map`).
2. Upload this folder's project files, including `.github/workflows/pages.yml` and `.nojekyll`. Exclude `.qoder/` (local editor permissions).
3. Use `main` as the default branch. In **Settings > Pages > Build and deployment > Source**, choose **GitHub Actions**.
4. Open **Actions > Deploy to GitHub Pages > Run workflow**. Future pushes to `main` deploy automatically.
5. Open the URL shown by the deployment, normally `https://YOUR-USERNAME.github.io/YOUR-REPOSITORY/`.

The workflow publishes only `index.html`, `bds_map.html`, `manifest.webmanifest`, and `.nojekyll`. The homepage redirects to the dashboard. Relative paths work under a repository subdirectory. Firmware, tests, and editor settings are not included in the Pages artifact.

If using Git locally, after creating an empty repository:

```powershell
git init -b main
git add .
git commit -m "Prepare BDS reader for GitHub Pages"
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
git push -u origin main
```

## Hardware and usage

- Open `bds_ant_read.ino` in Arduino IDE and select your ESP32 board.
- The sketch uses UART1 at **115200, 8N1**, RX **D4**, TX **D3**. These aliases depend on the board; verify its pinout and choose the correct GPIO numbers if the aliases are undefined. Connect the receiver TX to ESP32 RX, receiver RX to ESP32 TX if needed, and share GND. Use the module's specified power and logic levels.
- Upload the sketch, connect the ESP32 by USB, and close the Arduino serial monitor so the browser can open the port.
- Open the deployed HTTPS page in desktop Chrome or Edge. Click **選擇…**, select the ESP32 serial port, then click **連線** at **115200 bps**. The browser asks for device permission.
- GitHub Pages hosts the browser dashboard; it does not execute or upload Arduino firmware.

## Local checks

```powershell
node _sky_test.js
python -m http.server 8000
```

Visit `http://localhost:8000/` in desktop Chrome/Edge. Web Serial needs a supported browser and HTTPS or localhost. Internet access is needed for the MapLibre CDN and map tiles. No offline support is implemented; the manifest alone does not make this an offline app.

## Review findings and limits

- The satellite test fixture was missing its `talker` field; corrected to match the parser input.
- Existing UI placeholders are not implemented: collapse, coordinate format/copy, external map links, fit track, trip statistics, extra signal metrics, export/import, recording/replay, settings, and app installation. They must not be advertised as working features.
- Serial/NMEA processing occurs in the browser. Map assets and tiles are requested from external providers; tile requests reveal the viewed map area.
- The ESP32 sketch's `readStringUntil` may block on incomplete lines. Hardware behavior and board pin aliases require verification on the actual device.
- No license was supplied. Choose a license before inviting reuse.

References: [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site), [Web Serial](https://developer.chrome.com/docs/capabilities/serial).

