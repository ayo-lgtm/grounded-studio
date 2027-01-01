# Make my first ad

This takes about ten minutes, most of it waiting for the export. Nothing is paid for and nothing leaves your computer.

## 1. Open the studio

In PowerShell, from the `grounded-studio` folder:

```powershell
.venv\Scripts\python.exe studio.py
```

Your browser opens http://127.0.0.1:8710. Keep the PowerShell window open while you work. If something is missing, run the same line with `--check` at the end and it names what to install.

## 2. Say what the ad is for

Choose **Create an ad**. Fill in:

- **Brand.** Popmiles, Lexura and CaughtFirst already hold checked facts. Set up your own under **Brands**, or choose **Another brand** here and say what it does. The studio will not invent a claim.
- **Who is it for?** and **What problem do they have?** One sentence each, in the words that person would use.
- **Where will it run?** This sets the shape.
- **Video.** Optional. A screen recording of the product makes the strongest ad.

Choose **Write three openings**, read all three, and pick one. They make different arguments, so pick by argument, not by wording.

## 3. Watch it, then edit

Choose **Make the preview**. It is a quick, smaller version.

- Pick a shot to change its words, picture or length. Only that shot is redrawn.
- Everything saves by itself. **Undo** works, and so does **Restore** for any older version.
- If a name is said wrongly, use **Add pronunciation**.
- The **Helpers** tab suggests changes. Nothing changes until you accept it.

## 4. Export

Choose **Export full quality**. The studio checks the finished file for size, length, sound level, black frames and captions, and refuses to hand over one that fails.

Then choose **Download video**, or **Everything (.zip)** for the video, captions, cover, post text and a record of how it was made.

**Before you post:** watch it once at normal speed with the sound on. The checks cannot tell you whether it is good. The Windows voices also need a look at Microsoft's terms before you use one in a paid ad.

## 5. Get it ready to post

Open **Campaigns**, then **New campaign**. Draft a post, send it for approval, tick each part after you have looked at it, and download the upload kit. You post it yourself. The studio never posts for you.

## If something goes wrong

| What you see | What to do |
|---|---|
| "This project changed in another window" | Keep your version as a separate copy, or load the newer one and lose your last change. |
| An export stopped | Choose **Try again** on Home. Finished shots are kept. |
| The export is slow | Close other programs. With little memory free, the studio draws one shot at a time so it does not fail. |
| You deleted or broke something | **Restore** an older version, or **Bring back** an archived project from Home. |

## Back up your work

This saves every project, clip and export to one file. It is safe while the studio is open.

```powershell
.venv\Scripts\python.exe studio.py --backup "$HOME\Documents\studio-backup.zip"
```

To bring it back, restore into a new folder. It never overwrites an existing one.

```powershell
.venv\Scripts\python.exe studio.py --restore "$HOME\Documents\studio-backup.zip" --data data\restored
```

Provider keys are left out on purpose. Paste them again on the new computer.

## Totals for your own records

This writes counts, times and paid costs to a file on this computer. It holds no project names, words or footage, and it is never sent anywhere.

```powershell
.venv\Scripts\python.exe studio.py --totals "$HOME\Documents\studio-totals.json"
```
