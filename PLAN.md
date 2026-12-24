# Plan

**Goal:** bills shown in RPV end up in Kaarya's Sales Entries, checked by the clerk, under the clerk's own name.

## Decided

- Kaarya, not Google Sheets. Bill number without the L, party code in brackets, **NETAmount**.
- From the RPV screen, not from PDFs. Capture, check, correct, save, Next, repeat.
- Some RPV PCs have Windows 7 without Service Pack 1. No current Python installs there, so the main way is Kaarya's own page in the browser, where nothing is installed. This program is the second way.
- Launch together with Kaarya 1.4.3.

## Done

- [x] Reading in Kaarya's page (branch `rpv-capture` of Kaarya)
- [x] This program: Kaarya instead of Google Sheets, sign-in, a check of every bill, waiting bills
- [x] Reading zoomed-out bills; doubtful values are marked
- [x] An install folder for each Windows, with download buttons and `INSTALL.bat`
- [x] Automatic tests on Windows (Python 3.8 and 3.12) and of the installers

## Still to do

- [ ] Way 1 on a real Windows 7 PC with the real RPV
- [ ] Way 2 on a real Windows 7 PC with Service Pack 1: does Tesseract start?
- [ ] Does RPV accept the automatic click on Next?
- [ ] One clerk, one day, compared with the bills
- [ ] Release Kaarya 1.4.3
