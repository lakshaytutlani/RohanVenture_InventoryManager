# How to update the catalogues

Everything comes from the `photos` folder: one folder per range, one photo per
colour or design. The file name controls both the order and the label:

    05 M-5 - Cream.jpg
    |  |     |
    |  |     colour name (optional)
    |  code printed on the photo
    position in the catalogue

| To do this | Do this |
|---|---|
| Replace a photo | Save the new photo with the same file name |
| Fix a photo with the wrong label | Rename the photo with the right code and name |
| Fix two photos that are swapped | Swap their file names |
| Change the order | Change the number at the start of the name |
| Add a colour | Add a photo, such as `28 M-28 - Olive.jpg` |
| Remove a colour | Move its photo out of the folder |

A whole new range also needs a line in `RANGES` (and in `CATALOGUES`, if it
should appear outside the Full Range) at the top of `build.py`. A new catalogue
also needs a cover in `cover_photos.py`.

The cover pictures are studio-style photos made with AI (in `covers/`), recoloured
to match some of these photos. If a cover's photo is renamed
or removed, the first colour in that range is used and a note tells you.

The sample photos were corrected on a computer so the shade matches its name:
even light, no green tint. The untouched photos are in `photos-original/`, and
the colours used are at the top of `colours.py`. A new photo you put in `photos`
is used exactly as it is, so a good daylight photo always beats a corrected one.
Shades listed under `KEEP` in `colours.py` stay exactly as photographed. Running
`colours.py` again replaces any photo that has the same name in `photos-original/`.

Gaps in the numbers are fine. Use JPG or PNG photos, ideally square, taken in
even light and at least 1000 pixels wide.

Then double-click **Update catalogues.command**. It rebuilds every PDF, and
the page images for the website viewer, and opens
the folder so you can check them. If a file name has a problem, it tells you
which one and leaves the existing PDFs alone.

The live site changes only after the new files are pushed to GitHub.
