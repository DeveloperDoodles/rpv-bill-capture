# RPV Bill Capture

Reads the bill number, party code and net amount from the bill that **RPV** shows on the screen, and puts them into **Kaarya → Sales Entries**. A person checks every bill before it is saved. (Up to version 2 this went to Google Sheets. It doesn't any more: no Google account, sheet or login file is needed.)

There are two ways. **Try way 1 first on every PC.**

| | Way 1: in the browser | Way 2: this program |
|---|---|---|
| Install on the PC | **nothing** | Python, Tesseract, this program |
| Works on | every PC that can open Kaarya, also Windows 7 without Service Pack 1 | Windows 7 **with** Service Pack 1, Windows 10 and 11 |
| Needs | Kaarya 1.4.3 or newer | any Kaarya with Sales Entries |
| Extra | | F9 works inside RPV; can click RPV's Next button for you; keeps bills when Kaarya can't be reached |

## Way 1: in the browser

1. Open Kaarya, go to **Sales Entries** and press **Connect to RPV**. Pick the RPV window in the list and press **Share**.
2. The first time, check that the boxes are around the right values and press **These are right: save**.
3. For each bill: check the values beside the pictures, press **Enter**, click **Next** in RPV, come back to Kaarya. The next bill is read by itself.

If connecting doesn't work on a PC: press **PrtScn** in RPV, then **Ctrl+V** in Kaarya. The full guide is in Kaarya's employee guide, "Reading bills from RPV".

## Way 2: this program

### Installing

1. Get the program: **[Download everything (zip)](https://github.com/DeveloperDoodles/rpv-bill-capture/archive/refs/heads/main.zip)**. Right-click the zip, **Extract All**. Don't start anything from inside the zip.
2. Open the folder **`install`** and double-click **`CHECK-MY-WINDOWS.bat`**. It finds out which Windows this is and opens the right page:

   | Folder | For |
   |---|---|
   | `1-windows-7-without-service-pack` | Windows 7 without Service Pack 1: way 1 only |
   | `2-windows-7-sp1-32bit` | Windows 7 with Service Pack 1, 32-bit |
   | `3-windows-7-sp1-64bit` | Windows 7 with Service Pack 1, 64-bit |
   | `4-windows-10-and-11` | Windows 10 and 11 |

3. **Windows 7:** click each download button on that page once, wait until the downloads are finished, then double-click **`INSTALL.bat`** in the same folder.
   **Windows 10 and 11:** just double-click **`INSTALL.bat`**. It downloads what it needs.
4. Type Kaarya's address when it asks, the one you use in the browser, e.g. `https://192.168.1.100`.

`INSTALL.bat` can be started again at any time. It keeps what is already there and checks that the downloads aren't damaged.

### First time on a PC

Open a bill in RPV, zoomed out so that the whole bill is visible. Start **RPV Bill Capture** from the Desktop.

1. **2 Calibrate.** Draw a box around each value the program asks for: the party line (wide enough for the longest name), the invoice number, the amount, and the page number. If the end of NETAmount is cut off at the edge of the paper, draw the amount box around **Bill Amount** and also draw the one for **SRCNAmt**: the program subtracts it. RPV's **Next** button is optional. Save only when the values shown are right.
2. **3 Test reading.** Compare with the screen.
3. **4 Practice.** Everything as usual, but nothing is sent to Kaarya.
4. **1 Start.** Sign in with your own Kaarya name: your bills are entered under it. The password isn't saved.

### Every day

1. Press **F9** (also while RPV is in front) or **CAPTURE BILL**.
2. Check the values beside the pictures. Anything doubtful is red. Correct it if needed, tick **Urgent** if it is, press **Enter**.
3. Click **Next** in RPV and repeat. With **Click Next in RPV for me after each bill** ticked, the program does this itself and stops after the last bill.

- **Two-page bills:** the amount is on the last page. The program says so when RPV shows an earlier one.
- **"Already in Kaarya":** usually Next wasn't clicked.
- **Kaarya can't be reached:** the bill waits on this PC and is sent later, even after a restart. Kaarya then shows the time it was sent.
- **Saved something wrong?** Press **Correct last bill**.
- **RPV's zoom or window changed:** the program warns. Put it back, or run **2 Calibrate** again.

### The menu

| | |
|---|---|
| 1 Start capturing bills | |
| 2 Calibrate | first time, or when RPV's zoom or window has changed |
| 3 Test reading | reads the bill on the screen, saves nothing |
| 4 Practice | nothing is sent to Kaarya |
| 5 Kaarya's address | |
| 6 Check everything | says what is wrong and how to fix it |

### Updating

Double-click **`update.bat`**. Kaarya's address, the calibration, logs and waiting bills stay.

## When something doesn't work

Run **6 Check everything** first.

| What you see | What to do |
|---|---|
| `This folder is for another Windows` | Double-click `CHECK-MY-WINDOWS.bat`; it opens the right one. |
| `Not downloaded yet` | Click its button on the page, wait for the download, run `INSTALL.bat` again. |
| `is damaged. Delete it and download it again` | The download broke off. Do what it says. |
| Python did not install (Windows 7) | Install the update KB3063858 from the page, restart the PC, run `INSTALL.bat` again. |
| Tesseract is installed but doesn't start | This PC can't run it. Use way 1. |
| Kaarya's certificate isn't trusted | Install Kaarya's certificate as in Kaarya's install guide, or set `kaarya_ca_file`. |
| Values are often red | Zoom RPV in a little and calibrate again. |
| F9 does nothing | Another program uses it. Choose another key with `capture_hotkey`. |

## Settings

`settings.json` is made by the installation. Every setting is explained in [settings.example.json](settings.example.json); copy a line from there only to change something. `party_codes.csv` is optional (see `party_codes.example.csv`): codes that aren't in it are marked red. Without it, codes are compared with those already used in Kaarya.

These stay on the PC and never belong on GitHub: `settings.json`, `rpv_regions.json` (calibration), `party_codes.csv`, `logs`.

## For developers

```bash
python -m unittest discover -s tests -t .
```

Python 3.8 or newer (3.8 is the last one for Windows 7). Every push is tested on GitHub's Windows computers with Python 3.8 (32 and 64-bit) and 3.12, including `INSTALL.bat` of folders 2 to 4 (`.github/workflows/windows.yml`). GitHub has no Windows 7, so that has to be tried on a real PC. [PLAN.md](PLAN.md) says what is done and what isn't.
