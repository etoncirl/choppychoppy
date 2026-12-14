# ChoppyChoppy

A desktop tool for cutting pieces out of a PDF's pages and pasting them onto other pages. It's built for tidying up large scanned documents.

You see the same PDF twice, side by side. On the right you select a horizontal strip of a page (the **source**). On the left you pick where it should go (the **destination**). Press Enter and the strip is copied across. When you're done, export a new, clean PDF.

Typical uses:

- Gathering scattered answers or questions onto fewer pages
- Removing blank or unwanted pages from a scan
- Fixing pages that were scanned upside down
- Adding short captions under pasted sections

## Requirements

- **Python 3.9 or newer**
- **[PySide6](https://pypi.org/project/PySide6/)** for the Qt user interface
- **[PyMuPDF](https://pypi.org/project/PyMuPDF/)** for reading, rendering and writing PDFs

Install the libraries with pip:

```bash
pip install PySide6 pymupdf
```

It runs on Windows, macOS and Linux.

## Running it

Open a PDF directly:

```bash
python choppychoppy.py document.pdf
```

Or start it with no file and click **Open** on the toolbar:

```bash
python choppychoppy.py
```

Password-protected PDFs aren't supported.

## The window

The window has four columns:

| Column | What it shows |
|---|---|
| Far left | Thumbnails of the destination pages |
| Left pane | **Destination**: where chopped pieces are pasted |
| Right pane | **Source**: where pieces are chopped from |
| Far right | Thumbnails of the source pages |

Click a thumbnail to jump its pane to that page. Pages always fit the pane width, and the window can be resized freely.

### Selecting a slice

- **Right pane (source):** two red rulers mark the slice to chop, and everything outside it is dimmed. Drag either ruler to set the edges, or drag inside the slice to move both. The rulers stay fixed in the pane while the document scrolls beneath them.
- **Left pane (destination):** a slice of the same height marks where the piece will land. Drag anywhere in the pane to move it.

A slice never crosses a page boundary. Anything below the end of the page is shaded darker and ignored.

## How to use it

1. **Open** a PDF.
2. In the right pane, scroll to the part you want and set the red rulers around it.
3. In the left pane, move the slice to where the piece should go.
4. Press **Enter** (or click **Chop**). The piece flies across and is pasted in.
5. Repeat. Press **Backspace** to discard any source page you don't want.
6. Click **Export** to write the finished PDF.

### Colour coding

- **Red page:** discarded, so it won't be in the export.
- **Green and red page:** chopped from. The green parts were copied elsewhere; the red rest will be dropped unless you chop it too.
- **Blue tint:** a pasted piece. This shows in the preview only and is never exported.

### Rules

- A page can't be both chopped from and pasted onto. Pasted-onto pages vanish from the source column, and discarded or chopped pages vanish from the destination column.
- Chops can't overlap, either where they're taken from or where they're pasted.
- You can't chop when both panes are on the same page.

When a chop isn't allowed, the cursor changes to a "forbidden" sign.

## Toolbar

| Button | Shortcut | What it does |
|---|---|---|
| Open | | Open a PDF |
| Export | | Save the result as a new PDF |
| Chop | Enter | Copy the source slice onto the destination |
| Discard source page | Backspace | Discard (or restore) the source page |
| Add annotation | | Add a caption in a grey box under the destination slice |
| Rotate source page | | Turn the source page upside down, for pages scanned the wrong way up |
| Undo / Redo | | Step back and forward through your changes |
| Reset destination page | | Remove everything pasted onto the destination page |
| Clear page annotations | | Remove the captions on the destination page |
| Reset source page | | Undo all chops from (and any discard of) the source page |
| Reset all pages | | Clear everything (asks first) |
| Script length | | How many pages each script has (1–100); used by Shift + Page Down and the script buttons |
| Previous script / Next script | | Scroll both panes back or on by the script length |
| Close | | Close the PDF (your progress is already saved) |

Every reset can be undone.

## Other controls

| Input | Action |
|---|---|
| Mouse wheel / trackpad | Scroll the pane under the pointer |
| Up / Down | Scroll both panes together |
| Page Up / Page Down | Scroll the pane under the pointer one whole page, with the page's top at the top of the pane |
| Shift + Page Up / Page Down | The same, but a whole script (script length pages) at a time, e.g. from a script's first page to the next one's |
| Home | Scroll the destination to the source's page |
| End | Scroll the source to the destination's page |
| Right-button drag | Scroll the pane by dragging the page |

Zooming is turned off on purpose, because pages always fit the pane width.

## Saving and exporting

**Your progress saves automatically** after every change. It goes in a JSON file next to the PDF:

```
document.pdf  →  document [CHOPPING IN PROGRESS].json
```

When you open the same PDF again, your chops, discards, captions, scroll positions and script length all come back. The original PDF is never changed.

**Export** writes a new PDF, by default `document [CHOPPED].pdf`. It contains every page that wasn't discarded or chopped from, in order, with the chops pasted in.

Each page that had something pasted onto it becomes a single image, so nothing hidden is left underneath. That image matches the original scan's resolution, colour mode and JPEG quality, so the file stays about the same size. Export won't let you overwrite the original PDF.

## Performance

Pages are drawn in background processes, a few at a time and only near the part you're viewing. Scrolling stays smooth even with scanned PDFs of hundreds of megabytes.

## License

ChoppyChoppy is free software, licensed under the [GNU Affero General Public License v3.0](LICENSE) or any later version.

It uses [PyMuPDF](https://pymupdf.readthedocs.io/), which is itself licensed under the AGPL-3.0 (or a commercial licence from Artifex), and [PySide6](https://doc.qt.io/qtforpython-6/), licensed under the LGPL-3.0.
