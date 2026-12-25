# Drawing an original font in Typecraft

Choose **New design** in the studio toolbar. Your preset stays open behind this workspace. The sample layout uses the current preset until a model draws your first proof. Typecraft compiles the new outlines locally. It never fills missing characters with preset drawings.

## Start with a short sample

1. Name the family. Try `Night Candy` and set **Starting letters** to `BOO`. A sample can contain up to 32 English letters and spaces, with one to eight distinct case-sensitive letters. Repeats reuse the same drawing.
2. Describe the design. Try “A Halloween candy shop sign with heavy rounded strokes and melting drops below the baseline.” For a wider range of shapes start with `HOno`. The example buttons fill the prompt and sample without making requests.
3. Choose a [model](providers.md). **Local** expects a running chat completions service. For Groq choose **Cloud → Use Groq settings**, enter your key and choose **Save to keychain**. A key already saved for this URL works with the field empty.
4. Review the destination, data and request count. Select **Send locally and preview** or **Send to cloud and preview**. The model writes a brief, then draws the letters. Typecraft needs a model that can follow a structured vector drawing format. Shorter samples can help with truncated responses.
5. Inspect the shapes at several sizes. **Brief** shows the shared design decisions and measurements. **Checks** lists missing characters and flags problems by glyph. **Discard preview** returns to the previous design. **Accept preview** keeps the new outlines in memory.

## Iterate on the same font

- Select **B** and choose **Lock selection**. Clear the selection, select **O** and ask “Make the bottom drip longer and widen the counter.” Compare **Before** and **After**. Only the selected unlocked letters can change. A single edit can redraw up to eight characters.
- Choose **Expand set** and set the request budget. The default adds at most four characters. Select more batches to grow the alphabet faster. Each batch uses the same approved reference drawings. All batches in one preview are accepted or discarded together. Save between smaller runs to keep intermediate results.
- Try words in **Sample text**. An empty square marks a missing character. Review **History** and use undo and redo to revisit edits, expansions and locks.
- Use **Save project** to keep an editable [version 4 archive](projects.md). Use **Open** from the preset workspace or **Open original** here to resume. Sample text, zoom, credentials and the chat transcript stay out of the saved project. The brief may echo details from your prompt.

## What leaves the computer

| Action | Data sent with model name and instructions | Maximum HTTP attempts |
| --- | --- | --- |
| First proof | Prompt, then prompt with the brief and distinct starting letters | 4 |
| Refine | Prompt, brief and selected drawings with their advances | 2 |
| Expand | Brief, up to four reference drawings and up to four requested characters per batch | 2 per batch |

Each model call may retry once. **Cancel** discards the pending result and stops subsequent calls. A request already sent can still finish and incur charges. A local service can forward data. Only explicit model actions send design data. Opening, saving, inspecting, changing locks, undo, redo and export work offline.

## Download

**Export proof TTF** writes a subset with `-Proof` in its suggested filename. **Export TTF** becomes available once all 95 printable ASCII characters including space are present. Both routes [validate the exported bytes](quality.md). Errors block export. Warnings such as duplicate shapes or unusual proportions need visual review. Coverage alone cannot guarantee readable letters or a particular style.

Generated faces currently export as static TrueType. Preset projects retain their existing OTF, WOFF2 and variable options. For additional control, use the [revision CLI](revise.md) to export source for [visual review](review.md) or [spacing and kerning](spacing.md). Keep the accepted kerned TTF and pair file together. The project archive only stores per-character advances.
