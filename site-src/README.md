# Research website generator
The Google Sheets/GAS CMS writes ONLY published data into `cms/site.json` and published images into `cms/images/`. On push to main, GitHub Actions builds English and Japanese HTML pages, makes WEBP portrait/news image variants, and deploys `dist/` to GitHub Pages. News archives contain 10 posts per page, each article has its own stable link. Scientific research images are preserved losslessly. No GAS is contacted by website visitors.

The website owner runs the private GAS spreadsheet menu's GitHub publishing action. Do not commit credentials, draft records, private files, or unpublished images. This is a public repository and Git history can retain previously published content even after removal.
