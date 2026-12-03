# AO3 Wrapped 2026

...kinda

<img src="images/preview.png" alt="AO3 Wrapped preview" width="100%">

<img src="images/preview_charts_all.png" alt="AO3 Wrapped charts preview" width="50%">

## Google Colab

> [!WARNING]  
> Make sure to make a copy of the files and run it from there

Prettier version (like in the preview): [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/milephm/ao3_wrapped/blob/main/AO3_Wrapped_2026.ipynb)

Charts visualization (og by anulomufa and edited by me): [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/milephm/ao3_wrapped/blob/main/AO3_Wrapped_Charts_Only.ipynb)


## How to use/Tutorial

*(detailed guide on how to run can also be found inside the [Google Colab](#google-colab) file above)*

### 1. Export history: 
- Install the extension [`Tampermonkey`](https://www.tampermonkey.net/index.php) or any userscript manager you want.

- Create a new script in Tampermonkey by pasting code from [`userscript/ao3_wrapped.user.js`](userscript/ao3_wrapped.user.js). 

![Create new script](images/create_new_script.png)

- Open your AO3 History page (the url should be something like this: https://archiveofourown.org/users/*/readings), and choose **"Export AO3 Wrapped data"** 
from the Tampermonkey menu *(see image below)*.  

![Tampermonkey Menu](images/tampermonkey_menu.png)

- If there's no clickable export option in the menu then go to [chrome://extensions](chrome://extensions) (or your browser equivalent) and switch on **"Allow User Scripts"** in Tampermonkey's Details page. Refresh the page to see if it works now.

![Extension Details page](images/tampermonkey_details.png)

- Wait for your history to be processed and downloaded. Progress will be displayed in the tab title, try not to move away from the tag for too long.

### 2. Run: 
- Open [Google Colab](#google-colab) file of your choice.
- For `AO3_Wrapped_2026`, upload the exported json file(s) to the Files panel and choose **Runtime → Run all** to start. 
- For  `AO3_Wrapped_Charts_Only`, skip `#3. Login` and `#4. Data Collecting (Option 2)`, run the rest manually by clicking run on each cells and upload the files when asked.

### 
The userscript only reads your own AO3 History pages and saves the file to your computer. It sends nothing anywhere. Read it before installing it, and remove it when you're done.

## Repository

| File/Folder | What it is |
|---|---|
| `AO3_Wrapped_2026.ipynb` | The Colab notebook that makes the cards |
| `AO3_Wrapped_Charts_Only.ipynb` | The chart-based notebook |
| `ao3_wrapped.py` | The card renderer: colors, card layouts and the list of cards (`CARDS`) |
| `fonts/` | League Spartan and Noto Sans CJK |
| `userscript/` | History exporter script |

To run the renderer yourself: `pip install pillow numpy`, then `python ao3_wrapped.py ao3_wrapped_2026_readings.json --out my_wrapped`.

## Disclosure

### AI usage

This version was made with help from AI coding assistant (Claude). Parts that have been touched by AI:

- the userscript (`userscript/ao3_wrapped.user.js`), including the extra fields and the deleted works file
- the card renderer (`ao3_wrapped.py`) created from Figma design

I reviewed and tested the changes, but please read the code yourself before running it, especially the userscript.

### Security concerns

- The userscript runs while you are logged in to AO3. It can do anything your browser can do on AO3, so only install it after reading it. It only reads your own AO3 History pages and saves a file to your computer. It makes no requests to any other site.
- Paste the code in by hand and don't add an update URL, so it can't change without you noticing. Remove it once you have your file.
- The file you upload stays in your own Colab session (which runs on Google's servers) and is deleted when the session ends. The notebook downloads `ao3_wrapped.py` and the fonts from this repo's `main` branch each time it runs, so the code you run is whatever is on `main` at that moment. The Noto Sans CJK font is pinned to one version and checked against its hash.
- **Never give a notebook your AO3 password or cookies.** `AO3_Wrapped_Charts_Only.ipynb` still has its original login and cookie scraping cells so **AVOID** using it (not like it still works anyway lol). Use the userscript export and the notebook's "Load Data" cell instead.

## Credits

- **Original AO3 Wrapped** by [@kyucultures](https://x.com/kyucultures) on X ([soupbanana](https://github.com/soupbanana) on GitHub). [Original Reddit post](https://www.reddit.com/r/AO3/comments/1h6xlic/ao3_wrapped/).
- **AO3 Wrapped 2026** by [lynxlaurel](https://github.com/lynxlaurel/ao3_wrapped_processing), which this repo is based on: [Reddit post](https://www.reddit.com/r/AO3/comments/1y9eme5/ao3_wrapped_2026/) and [how it works / security details](https://www.reddit.com/r/AO3/comments/1y9eokp/ao3_wrapped_2026_technical_details_post/).
- **V1 chart notebook** from [anulomufa/AO3-Wrapped](https://github.com/anulomufa/AO3-Wrapped).
- **Fonts:** [League Spartan](https://www.theleagueofmoveabletype.com/league-spartan) and [Noto Sans CJK](https://github.com/notofonts/noto-cjk), both under the SIL Open Font License.
