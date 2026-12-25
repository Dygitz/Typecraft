# Editing and locking a letter

Select a letter in the studio grid and choose **Edit outline** under Design. The canvas displays the closed cubic contours from Fontcel, including each on-curve node. Drag a node or focus it and use the arrow keys. Shift moves ten units at a time. Moving a node translates its incoming and outgoing handles by the same amount. Choose **Save and lock** to validate this drawing and add it to history. To keep an existing drawing unchanged through future family-wide edits, choose **Lock drawing** directly.

## Compare two versions

1. Start with geometric and lock lowercase **a**.
2. Choose the double-storey **a** in Design. The family regenerates, but the locked letter and its advance remain in use, including in **á**.
3. Open **Edit outline** for **a**. The two views use the same scale. A warning appears when the roles, nodes or curve handles differ.
4. **Keep locked drawing** leaves the original in place. **Use generated and unlock** replaces the complete drawing with the alternative shown and resumes regeneration for that letter. Undo restores the lock.

The canvas starts a new draft for each letter and revision. A point index only identifies a node within this draft. The editor never moves a point by matching its index with one from a different build.

## What persists

The current scope is A–Z and a–z in the static Regular face. The document stores each locked drawing under its case-sensitive letter. Its identity pairs the Unicode value (for example, `U+0052`) with `wght=400`. Fontcel's temporary IDs stay inside each import. Each drawing holds the advance and up to 16 closed cubic contours with a total of at most 128 nodes. Every node stores its position, smooth flag and optional handle pairs.

A lock records how many relative operations were already present when the snapshot was saved. Later slant and advance edits apply to the locked drawing once. The unlocked alternative replays all relative edits on the new generated base. Undo, redo, restore and [project files](projects.md) retain these choices.

Each imported base keeps its current Fontcel ID when Typecraft applies a saved outline. Direct accented composites continue to reference that base. When its advance changes, the compiler adjusts their advance by the same delta and shifts the accent by half that delta. Check accent placement visually after large edits. The editor does not redesign accent shapes or support independent accent adjustments yet.

## Protocol

A TTF preview includes a `glyphs` map indexed by letter. Each item has `current`, `dependents` and `incompatible`. A locked letter also has a `generated` candidate for side-by-side comparison. Submit a worker request with method `drawing`, the letter in `glyph`, and a full copy of the edited `current` drawing in `drawing`. Send `null` to release the lock. The matching document operation uses `op` instead of `method`.

The worker compiles a candidate before committing. Revision checks, validation failures and cancellation have the same semantics as a prompt edit. Font files contain the resulting geometry. Save the editable project to keep the lock and revision history.
