# Dot's Bench

A Blender add-on for making real things: get a model to the right
real-world size, add exact-size features to it, and cut it into printable
pieces. (It used to be called Print Splitter.)

* **Scale & Fit:** size models against a head, a body part, a real-world
  object (card, battery, board…), a scan or photo with a known distance, or
  the print bed.
* **Split:** cut with planes at any angle. Every piece gets a flat, closed cut
  face and pins, magnet pockets or screw holes to join it back up. It can also
  work out the cuts that make a big model fit your bed, and hollow pieces.
* **Stamp & Cut:** click exact-size holes, slots or your own shapes onto a
  model (or fill an area with them) and cut them out or add them on.
* **Mold Making:** check a master for undercuts and air traps, preview how it fills, find the way
  it comes out, lay out the parting, work out how much silicone,
  plaster or concrete to mix, and build the printed parts of a silicone
  mold (a box to pour it in, or a hard shell round a silicone skin), a
  printed mold to pour concrete or plaster straight into, a plaster mold
  for slip casting, or a sprue tree for lost wax.
* **Export:** 3MF or STL at true millimetre size for the slicer.
* **My Library:** your own printers, materials, default settings and stamps,
  kept in a folder you choose. Use a synced folder and every computer has
  the same setup.

Works with Blender 4.2 and newer as an extension, and should also work as a
legacy add-on in 3.6 to 4.1 (5.1 and 5.2 are tested).

## Install

Download `dots_bench-<version>.zip` from the
[Releases](https://github.com/ubergeekseven/Blender-custom-tools/releases)
page; don't unzip it. Or build it yourself:

```
python tools/build_zip.py        # writes dist/dots_bench-<version>.zip
```

* **Blender 4.2+:** Edit > Preferences > Get Extensions > ⌄ (top right) >
  Install from Disk… and pick the zip.
* **Blender 3.6–4.1:** Edit > Preferences > Add-ons > Install… and pick the zip.

**Coming from Print Splitter?** Uninstall it first (Preferences > Get
Extensions, or Add-ons). Dot's Bench is a new add-on to Blender, so they
would otherwise both be on. Models made with Print Splitter keep working:
cut pieces, pins, matching points and stamps are all recognised. Panel
settings saved in old .blend files (head measurements, pin size…) go back to
their defaults.

The tools are in the 3D Viewport sidebar (press **N**), on the **Dot's Bench**
tab.

### Pie menu and pop-outs

**Shift + Alt + D** in the 3D Viewport opens a pie menu at the mouse: start
stamping, open the Stamp Settings, Fill an Area, Scale & Fit or Split panel
right there, Apply Stamps, Mold Making or Export. Handy with a 3D mouse,
when the sidebar is closed.

### Preferences

Edit > Preferences > Add-ons (or Get Extensions) > Dot's Bench:

* **Show in the sidebar:** hide the areas you aren't using.
* **Library Folder:** where your printers, materials, defaults and stamps
  are kept (see My Library).
* **Pie menu:** change its hotkey.

Blender doesn't let an add-on colour its own sidebar tab: tab colours come from
the theme (Preferences > Themes) and apply to every tab. Drag the sidebar's
edge to make it wider; Blender remembers the width.

## Scale & Fit

Pick what you're sizing at the top of the panel; the panel then shows the
tools for that job. Every workflow has a **reference** (what you measure
against) and an **item** (what you're sizing), named for the job: head and
mask, hand and glove, finger and ring…

### Matching points

Most workflows size the item by **matching points**. A point marks the same
spot on both, such as the crown of the head on the head and on the mask.

* Shift + right-click a surface to put the 3D cursor there, then click
  **Add on …**. In Edit Mode, the point goes at the centre of the selected
  vertices instead. Select an eye hole's rim to mark the hole's centre.
* Points have names and pair up by name. Built-in references come with their
  points already placed; the panel lists them, and **Mark on …** adds the
  matching one to the item. Points you place yourself are called Point 1,
  Point 2…, and Point 1 on one pairs with Point 1 on the other.
* The panel shows how much the item needs scaling. **Fit … to Points** then:
  * **Scale only:** resizes evenly; the item stays where it is (2+ pairs).
  * **Scale and move:** also moves it onto the reference (2+ pairs).
  * **Scale, move and turn:** best fit of size, position and rotation (3+ pairs).
  * **Stretch per axis:** resizes X, Y and Z separately. This changes the
    shape, so only use it when you mean to; it needs points spread out in
    every direction.

**Clearance** (head and body workflows):
* **Check Fit** colours the reference: red where it goes into the item,
  orange where the gap is under *Min Gap*, green where it fits, grey where the
  item is out of range.
* **Scale to Clearance** grows or shrinks the item about the reference's
  centre until the closest gap is exactly *Min Gap*.

### Head: masks, helmets, hats

1. Measure the head:
   * **Width:** widest point above the ears, ears not included.
   * **Length:** between the eyebrows to the furthest point at the back.
   * **Height:** chin to the top of the head (a book flat on the head helps).
   * **Pupil distance:** centre to centre, looking into the distance (adults
     about 54–74 mm, children often 48–56). An optician has this number, or
     measure it in a mirror with a ruler.

   The panel shows the circumference those numbers imply; check it against a
   tape measure. Or enter a hat size (US/UK like 7¼, or EU in cm) to set width
   and length.
2. **Add Head From Measurements** builds a head with eyes at the pupil
   distance, a neck, and named points: crown, eyes, nose tip, chin, ears and
   back of head.
3. Pick the mask as the item and mark its matching spots: the crown, the
   centre of each eye hole (select the hole's rim in Edit Mode, then
   **Mark on Mask**), the chin…
4. **Fit Mask to Points**, then **Check Fit** and **Scale to Clearance**.
5. **Check Eyes** reports, for each eye, how many degrees are clear outward,
   inward, up and down through the mask, whether straight ahead is clear, and
   how far each marked eye hole is from the line of sight. It draws the
   limits as sight lines.

**Your own head scan** is the most accurate reference. A phone app
(Polycam, KIRI Engine, Scaniverse) can make one. Open *Imported reference*:
**Import Scan or Model** brings it in at real size, guessing metres for
scans. Then calibrate it with a known distance (below), and mark the eyes and
other points on it with **Add on Head** using the same names.
**Scale Head Model to Measurements** stretches a head model's whole bounding
box to your three measurements. Don't use it on a mask: ears or horns would
count toward its size.

### Body part: gloves, bracers, rings, armour, props

Choose a part, enter its measurements and click **Add …**. Each comes with
named points:

| Part | Measurements | Points |
|---|---|---|
| Hand (left/right) | length (wrist crease to middle fingertip), width across the knuckles, or glove size | wrist, each fingertip, thumb tip |
| Grip | diameter, length | top, bottom |
| Wrist and forearm | wrist and forearm circumference, wrist to elbow | wrist, elbow, outsides |
| Finger | ring size: US/Canada, EU/ISO (inside circumference) or diameter | base, tip |
| Foot (left/right) | length, width at the ball | heel, toe tip, ball inside/outside |
| Torso | chest, waist and neck circumference, shoulder width, waist to neck | neck front/back, shoulders, chest, waist |
| Whole body | height | top of head, chin, shoulders, hands, heels |

### Real-world object

Add an object at its real size with named points: an ID/bank card,
A4/A5/Letter paper, 150/300 mm rulers, coins, batteries (AA to D, 9 V,
18650, 21700, coin cells), 3 and 5 mm LEDs, Arduino Uno/Nano, Raspberry Pi
Pico, 4/5 and Zero and ESP32 boards, disc magnets, miniature bases and
28/32 mm scale figures. Board sizes marked *approx.* vary by maker.

A typical use: photograph something next to a bank card, bring the photo in
with **Image**, add the card, mark its four corners on the photo and **Fit to
Points**. The photo is now true size.

### Known distance: scans, photos, any model

**Import Scan or Model** (STL, OBJ, PLY, glTF, FBX, with a units choice) or
**Image** (a photo on a plane, facing front, side or top). Then:

1. Select the object, put the cursor on a spot whose position you know and
   click **Set A**; do the same for **Set B**. The panel shows the current
   distance.
2. Type the **Real Distance** and click **Scale to Match**. **Uniform** keeps
   the shape; **Along A-B only** stretches just in that direction.

### Fit the print bed

Scales the selection evenly to fill the bed (with a margin). *Allow turning*
sizes for the best orientation.

## Splitting a model

**Get the size right first.** Holes, pins, pockets and screw holes are made at
their real size, so scaling pieces after cutting makes them stop fitting. The
Split panel shows the model's size with a **Size Is Final** button; if you
haven't clicked it, **Split** asks before cutting. If pieces or pins are
scaled after cutting, even with the scale applied, the panel lists them with
their new sizes, and **Undo Scaling After Cut** puts them back.

1. Select the model and click **+** next to *Cut Plane*. A grid plane appears
   through the middle. Its blue Z axis is the cut direction: the piece on that
   side becomes `<name>_A`, the other `<name>_B`.
2. Move and rotate the plane (G, R) to where you want the cut.
3. Under **Connectors**, choose how the pieces join, then **Auto Place**. It
   finds spots on the cut with enough material and marks each with a wire
   cylinder. Drag them around, add one at the 3D cursor, or clear them.
4. **Split**. The original is hidden, not deleted.
5. Select the pieces and **Cut Face Down** to rest each on its cut face at Z = 0.
6. **Export for Printing** (see below).

To cut again, click any piece and add a new plane; it goes on the selected
piece. Cutting `Mask_B` gives `Mask_B_A` and `Mask_B_B`.

### Connectors

* **Pins:** hexagonal pins printed lying on a flat side, so layer lines run
  along the pin, in round holes with the corners against the wall.
  * *Pin Size* is corner to corner, and *Pin Length* is the total; half goes
    into each piece.
  * *Clearance* is added to the hole: 0.1–0.3 mm for a glued fit, 0 or less to
    press fit.
  * *Extra Depth* leaves room for glue, and *Pin Chamfer* bevels the ends.
* **Magnets:** a pocket for a disc magnet on each side, so the pieces come
  apart (detachable ears, lids). Check the polarity before gluing magnets in.
* **Screws** (M2–M5):
  * Piece A gets a clearance hole out to its outer surface, with a recess for
    the head and *Under Head* mm of material left above the cut. *Head on
    Piece B* swaps the sides.
  * Piece B gets a hole for a brass heat-set insert, or a pilot hole the screw
    taps into.
  * Split tells you the screw length to buy, e.g. "use M3 x 8 mm screws".
  * Sizes come from a table of typical values; check them against your
    inserts' datasheet.

Holes are cut as true circles (the polygon sits outside the circle), so a hole
is never smaller than the size shown.

### Auto split and hollow

* **Suggest Cuts to Fit Bed** adds the fewest evenly spaced cut planes that
  make every piece fit the bed (with the *Fill* margin). They're ordinary cut
  planes: move or turn them, or add your own.
* **Split at All Planes** cuts at every visible plane in the order they were
  added, splitting each piece a plane crosses. With *Auto Place Connectors* on,
  every cut gets connectors; markers you placed on a plane are used where
  they fall inside a piece. Pieces are named `<name>_part_01`, `_02`…
* **Hollow** turns the selected object into a shell with *Wall* thickness,
  with an optional drain hole through its lowest point. Hollow after
  splitting, so connector holes keep a wall round them.

### Methods

* **Boolean (Exact)**, the default: Blender's Exact boolean solver. It handles
  hollow shells (where the cut face is a ring) and multiple islands. The mesh
  should be watertight.
* **Bisect + Fill:** cuts the mesh and fills the open cut. Try it, or *Hole
  Tolerant*, if the boolean gives an empty or broken piece.

## Exporting for the slicer

**Export for Printing** (under Split) writes the selected pieces and pins at
true size in millimetres:

* **3MF** (default): one file holding every piece, stating it's in
  millimetres. Bambu Studio, OrcaSlicer, PrusaSlicer and Cura load each piece
  as its own object.
* **STL:** one file per piece, named after it. STL has no units; slicers read
  it as millimetres.

Cut planes and hole markers are left out even if selected. The status bar
shows the size, and the system console lists every piece. Set **Bed** to your
printer's build volume (256 × 256 × 256 mm suits Bambu X1, P1 and A1). Export
warns about pieces too big for it in every orientation.

## Stamp & Cut

Place exact-size shapes on a model, freeform sculpt or not, and cut them out
or add them on: holes, slots, recesses, bosses, or any shape you model
yourself (an air hole for an orchid pot, a logo, a socket). It's on the
**Dot's Bench** tab, under **Stamp & Cut**.

1. **Size the model first.** Stamps are made at their real size.
2. **Stamp Onto** is the model that gets cut or added to; left empty, it's
   the selected object. Choose **Cut** or **Add** and a shape:
   * **Round** (Size is the diameter), **Rectangle**, **Slot** or **Hexagon**
     (Size is across the flats). Round shapes are circumscribed, so a hole is
     never smaller than the size shown.
   * **Custom:** any mesh object as the **Brush Shape**, at its real size
     times *Scale*, turned the way it sits in the scene. **Into Surface**
     says which side of it goes into the model: *Bottom* (the default),
     *Top*, *Front*, *Back*, *Left*, *Right*, or a face you pick with the
     eyedropper (or **E** while stamping). No need to remodel or rotate the
     shape. It is centred on the point you click. A cut goes in that side
     first, its far end just above the surface; an add stands on that
     side, just sunk in. The brush shape can't also be the model: if it's the
     selected object, set **Stamp Onto**.
3. **Depth** is how far a cut goes in (more than the wall for a hole right
   through), or how high an added shape stands. **Overlap** reaches a little
   the other way, so the cut is clean on curved surfaces. **Facing:**
   *Surface* points the shape along the surface, *View* straight at you.
4. Click **Stamp**. An outline follows the mouse over the model; rest the
   mouse and it shows the cut. While stamping:

   | | |
   |---|---|
   | Click | place a stamp |
   | Ctrl + Wheel | size up/down 5% |
   | Shift + Wheel | turn 15° |
   | Alt + Wheel | depth ± 0.5 mm |
   | Shift + Alt + D | pause and open Stamp Settings at the mouse (type exact values, then **Stamp** carries on) |
   | F / Shift + F | next / previous side of a custom shape into the surface |
   | E, then click the brush shape | that face goes into the surface |
   | Tab | switch Cut / Add |
   | Backspace | remove the last stamp |
   | Esc, right-click, Enter | done |

   The wheel on its own, the middle mouse button, the numpad and a 3D mouse
   (SpaceMouse) still move the view. Move the mouse over the sidebar to change
   any setting there mid-stamp; the outline follows.
5. Stamps stay separate objects until you **Apply Stamps**: **Select**
   them to move or delete some, or **Clear** them all. They follow the model
   if you move it.

**Fill an Area** places many at once with the current shape. Select faces in
Edit Mode to fill just those, or nothing to fill the whole model.
* **Rings:** rows round the model's Z axis, spaced *Spacing* apart round
  each ring and *Row Spacing* between rings, every other ring shifted half a
  step. Made for vases and pots.
* **Even Spread:** an even spread over any shape, no two closer than
  *Spacing*. Change *Seed* for a different spread.

**Solver:** *Auto* uses Blender's fast Manifold boolean when the model is
watertight (every edge joins two faces), otherwise the much slower Exact one;
the panel warns when that happens. On a big sculpt, remesh it (Voxel Remesh)
to make it watertight, or turn *Live Result* off while you place stamps.

## Mold Making

Everything you decide before a mold gets made, then the printed parts of a
silicone mold (a box to pour it in, or a hard shell round a thin skin), or
a printed mold that concrete or plaster goes straight into, a plaster mold
for slip casting, or a sprue tree for lost wax. It's on the **Dot's Bench** tab under **Mold
Making**, and in the pie menu. Work down the panel:

1. **Master.** Select the model (or pick it in **Master**). The panel shows
   its size and whether it's ready: watertight, with even scale. **Clean Up**
   merges doubled points, fills holes and points every face outwards,
   keeping all the detail. **Rebuild Solid** remakes it as one closed solid
   (voxel remesh) when Clean Up isn't enough. **Apply Scale** appears when
   the scale is uneven.
2. **How It Comes Out.** Choose **In Two Halves** (a mold that splits
   apart) or **One Way** (an open-top mold the cast lifts out of), and the
   direction. **Check Draft** colours the master: green releases, yellow
   drags (walls with less than the **Min Draft** angle), red locks the mold
   (undercuts). **Best** tries every direction and keeps the one with the
   least red.
3. **Pouring & Air.** Suggestions you can move or delete; nothing changes
   until you say so.
   * **Best Way Up** tries the master every way up (straight and tilted
     45°) and lists the best three: least locked surface, then fewest air
     traps. **Turn** turns the master that way.
   * **Suggest Pour & Vents** marks a pour point and a vent at every other
     high point where air stays trapped, for the master poured as it
     stands. **Fill From Top** pours in at the open top's middle (one-way
     molds) or the highest point with a clear way up; **Bottom** puts the
     pour point at a low, thick section, for a feed tube that pushes the air
     up ahead of the liquid. The box, shell and printed mold put their
     spout or funnel at your pour point and vents at the other markers. It
     also tells you about holes right through, which need a blocker or a
     core.
   * **Fill Preview** fills the master layer by layer from your pour point
     and vents (or the suggested pour point alone) and shows in red where
     air would be trapped. **Vent the Pockets** adds a vent at the top of
     each one; run the preview again to check. **Detail** sets how fine the
     preview is.
4. **Parting.** **Suggest Parting** puts a flat plane at the master's widest
   outline across the pull direction. **Add Parting Plane** adds more, for
   molds in three or more pieces; move and turn them freely. They are
   normal Split cut planes. **Curved Parting** makes a surface that follows
   the widest outline when a flat plane can't; it's an ordinary mesh, so
   edit or sculpt it to move the line.
5. **Silicone Box.** Builds the printed pieces of a box to pour silicone
   into round the master:
   * **One Piece**: for a master with a flat back. The back sits down into
     a shallow recess in the base (**Seal**, 0.6 mm), so silicone can't
     creep under it; the cast comes out that much shorter. The cast is
     poured into the open back. Select several masters for a **tray**: one
     box round all of them, poured at once. **Space Out** lays the
     selected masters out in a grid with **Gap** between them.
   * **Block**: one solid block for a master with no flat back, cut open
     once cured. The master hangs inside from a printed **hanger**, a bar
     across the walls' top with a rod (**Hanger Rod**) down to the master's
     highest point (or your pour point); the rod's hole in the block is
     where the cast goes in. Cut the block open with a wavy cut so the
     halves line themselves up.
   * **Two Part**: a closed mold in two halves. The master sits half sunk in
     a printed **parting board** at the parting from step 3 (the curved
     surface, a level parting plane, or else the widest outline). Round
     **Keys** in the board line the halves up. **Pour Spout & Vents** makes
     a tapered spout at your pour point (or the highest air trap) and a thin vent for each other
     one above the parting, each shaped to sit on the master: glue them on
     before pouring. Two-part boxes always part up and down (Z).
   * **Follow Shape** walls follow the master's outline at the silicone
     thickness and use much less silicone than **Square**.

   The walls are a ring that sits in a groove in the base plate; seal the
   seam with clay or hot glue. The panel shows how much silicone to mix
   (for each half of a two-part mold), and **How to Pour** lists the steps.
   **Hollow** makes the master a closed shell to print it with less
   material (no drain hole, so silicone can't get in).
6. **Skin & Shell.** A thin silicone skin held in a hard printed shell
   (a mother mold): much less silicone than a box for big masters. The
   shell's inside is the master grown by the **Skin** thickness. It splits
   in two at the parting (as for the two-part box) and its **Flanges** bolt
   together, with pockets under the lower flange that hold the nuts (M3 to
   M6). **Lugs** are round pockets inside the shell: the silicone fills
   them and they lock the skin in place. **Ribs** stand out of the shell
   on a grid, so a thin shell stays stiff.
   * **Poured**: the master hangs inside the closed shell from a printed
     **Stem** through the top; silicone goes in through the **Pour** hole
     and vents let the air out of the high points. Afterwards the stem's
     hole is the cast's pour channel.
   * **Brushed**: brush the skin on, then press the shell halves on over a
     last, thickened coat that fills the lug pockets.

   Cut the skin along the seam to take the master out. The panel shows the
   silicone for the skin and **How to Make It** lists the steps. It warns
   when the shell grips undercuts that the skin has to flex out of.
7. **Printed Mold (Concrete, Plaster).** A printed wall round the master,
   stiffened by ribs, that splits along every parting plane (level, upright
   or tilted) and the curved parting. Each parting gets a flange with bolts
   (nuts in pockets underneath) and round keys that line the pieces up.
   **Add Planes to Fit Bed** adds parting planes until every piece fits
   your printer's bed.
   * **Open Top**: the master's top is the face you pour into (stepping
     stones, tiles, planters). For a hollow cast, **Core** fills the inside:
     **From Opening** works it out from the opening at the top, or **Pick
     Object** uses one you modelled. Its **Arms** bolt to a flange round the
     top so it can't move or float up in the wet mix.
   * **Funnel**: a closed mold filled through a funnel at the highest point,
     with vents at the other air traps.

   Every piece is checked against **Min Draft**: it has to pull straight
   off the cast, away from its partings. Any that can't, or that are too
   big for the bed, are listed in red. The panel shows how much to mix for
   one cast.
8. **Plaster Mold (Slip Casting).** The master stands with its opening (a
   flat top) up. **Build Plaster Mold** makes a printed **spare** to glue on
   the top: a collar that widens as it rises, so the mold holds a reservoir
   of slip, with a small ledge (**Trim Ledge**) that marks where to trim the
   cast. Plaster is poured round master and spare inside printed walls and
   a base, as with the silicone box.
   * **Drop-Out**: one piece, for cups, bowls and tapered pots. It's poured
     upside down, the spare standing on the base.
   * **Two Part**: split at your level parting plane (or the widest
     outline) with a printed board and round natches.

   **Plaster** sets how thick it is round the master (25-40 mm soaks up
   the slip's water best). The panel shows the plaster and water to mix, by
   weight (100:70), for each pour.
9. **Lost Wax (Sprue Tree).** Select the wax patterns (or just the master)
   and **Build Sprue Tree**. Each pattern is fed at its thickest part,
   through the side or top so metal runs down into it, by a runner as thick
   as that part (**Runner / Thickness**, within **Min** and **Max**). The
   runners rise to a trunk at **Runner Angle**, the trunk to a pour cup, and
   a vent runs up from every other high point. The panel lists each runner,
   the flask it needs, the investment to mix and the metal for one pour
   (pick the metal as the cast material: bronze, silver, brass, aluminium
   and pewter are listed).
10. **Materials & Amounts.** Pick the mold material and the cast material.
   Smooth-On's Dragon Skin (10 Fast, 10 Medium, 20, 30), Sorta-Clear (18,
   37, 40), Mold Star (15 Slow, 30), Rebound 25, Ecoflex 00-30 and OOMOO 30
   come with the numbers from Smooth-On's data pages, and the panel shows
   each one's ratio, pot life, cure time and hardness. There are also
   general platinum and tin silicones, plaster and printed molds. Casts:
   concrete, plaster, gypsum cement, slip, wax, resin, silicone and
   Smooth-On Crystal Clear 200. **Work Out Amounts** gives
   ml, grams, part A and B, and cost for one cast, a poured box with your
   wall thickness, and a brushed or poured skin. Open **Edit Mix Numbers**
   to put in your own data sheet's density, ratio, shrinkage and price: the
   presets are typical numbers, not your product's. Slip shrinks as it
   dries, so the panel tells you what to scale the master to.
11. **Printer & Export.** Pick your printer (Bambu H2D, H2C, H3C, X1 Carbon, A1 mini,
   Elegoo Mars 2 Pro, or Custom). It fills in the bed size, and it's the
   same printer and bed as in Split and Scale & Fit, so you set it once.
   FDM and resin each keep their own fit gap and minimum wall. **Export Mold Pieces** writes the selected pieces as
   one 3MF or an STL each, each laid on its biggest flat face, and warns
   about any piece too big for the bed. **Label Pieces** engraves the
   **Label** (or the master's name) and a number on each piece (the
   selected ones, or all of them), on a flat patch of its outside that
   never touches the silicone or the cast. A label that won't fit is tried
   smaller; a piece with no room is named. For a logo or other mark, use
   **Stamp & Cut** on the pieces with your own shape.

All the plan objects (draft map, markers, partings, box, shell, mold and plaster pieces) go in a **Mold Plans**
collection, one per master, and are never treated as the master.

The undercut check, air traps, curved parting and amounts are adapted from
[EasyMold](https://github.com/M1STERS/EasyMold) (GPL-3.0-or-later), with thanks.

## My Library

Everything you add yourself is kept in one folder of plain files. Choose it
in **My Library** (in the sidebar) or in the add-on's preferences. Choose a
synced folder (NextCloud, Dropbox…) and point each computer at it: they all
get the same printers, materials, defaults and stamps. To share your setup,
give someone the folder, or just one file from it.

```
<your folder>/
  README.txt
  printers.json    your printers
  materials.json   your mold and cast materials
  defaults.json    the settings new files start with
  stamps/          <name>.json settings and <name>.blend brush shape
```

Missing subfolders and files are made when you choose the folder; files
already there are never overwritten. The add-on writes only when you press
a Save or Delete button.

* **Printers:** set the bed size, then press **+** beside the printer list
  (in Split, Scale & Fit or Mold Making) and name it. It appears at the end
  of every printer list. **-** removes the chosen one.
* **Materials:** in Mold Making > Materials & Amounts, change the numbers
  (Edit Mix Numbers), then press **+** beside Mold or Cast.
* **Defaults:** set things up the way you like (printer, bed, split, stamp
  and mold settings, your measurements), then press **Save as My Defaults**.
  Every new file starts with them. **Load My Defaults** puts the current
  file back to them.
* **Stamps:** Stamp & Cut > Stamp Library > **Save This Stamp** keeps the
  shape, size, depth, side into the surface and, for a custom shape, the
  brush itself. Click a saved stamp to use it: its brush comes into the file
  in a **Library Brushes** collection.
* **Asset Browser:** **Show Stamps in Asset Browser** adds the stamps folder
  to Blender's Asset Libraries, so saved brushes show with previews and can
  be dragged in.

The .json files can be edited by hand: a printer is
`{"name": "My printer", "type": "FDM", "bed": [250, 210, 220]}`.

The folder setting itself is stored with Blender's preferences, so it is set
once on each computer.

## Help Videos

The **Help Videos** panel (at the bottom of the Dot's Bench tab) records
how-to videos of the tools, played in your own Blender with captions and
callouts, ready to put on a website.

- Click a video's button. The window goes full screen on a 16:9 monitor
  (1080 lines or more, at 100% scaling if there is one), and the video plays
  in a scene of its own on Blender's monkey head. It's filmed with ffmpeg,
  which must be installed and on the PATH.
- Don't move the mouse over Blender or put other windows on top while it
  plays. **Stop Video** ends it early, and nothing is saved.
- Afterwards the window, layout and your scene come back, and the video's
  scene is deleted. In the video folder (set in the panel; by default
  *Videos\Dot's Bench Help* in your home folder) you get `name.mp4`
  (1920×1080, 30 fps, no sound) and `name.vtt`, the captions as subtitles
  for a web player's `<track>`.

The scripts are in `tutorial/scripts.py`: each is a generator that shows
captions, clicks buttons and moves the view, and yields how many seconds to
hold. Videos so far: Silicone Box, Skin & Shell, Printed Mold, Plaster Mold,
Lost Wax.

### Live Link

**Live Link** lets a program on this computer, such as Claude Code, run Python
in your open Blender: that's how the videos were written and tested. It only
listens on 127.0.0.1, needs a key that it writes to
`%TEMP%\dots_bench_live_link.json` while on, and is off until you turn it on.
Anything sent through it can change or delete things in your open file, so
turn it off when you're done. From a terminal:

```
python tools/live_link_client.py -c "bpy.app.version_string"
python tools/live_link_client.py some_script.py
```

## Units

Settings are in millimetres. By default one Blender unit is one millimetre,
which is what STL, 3MF and OBJ files from printing sites use. Choose *Scene
units* if your scene uses Metric with a unit scale.

With the default, Blender's own panels may label sizes in metres (a 150 mm
head shows as "150 m") when the scene is Metric at Unit Scale 1. The model is
fine; only the label is off. Export for Printing always writes true
millimetres. Other exporters may apply the scene's unit scale and write the
wrong size, so check sizes in the slicer if you use them.

## Releasing

1. Bump `version` in `dots_bench/blender_manifest.toml` (and `bl_info` in
   `dots_bench/__init__.py`).
2. On GitHub: Releases > Draft a new release > create tag `v<version>` >
   Publish. The Release workflow runs the tests, builds the zip and attaches
   it to the release.

## Tests

Tests run in real Blender, without a window:

```
blender -b --factory-startup --python tests/test_fit_split.py
blender -b --factory-startup --python tests/test_stamp.py
blender -b --factory-startup --python tests/test_mold.py
blender -b --factory-startup --python tests/test_library.py
# or, with the PyPI module (pip install bpy):
python tests/test_fit_split.py
python tests/test_stamp.py
python tests/test_mold.py
python tests/test_library.py
```

## Code layout

```
dots_bench/
  __init__.py      registers everything, in sidebar order
  prefs.py         add-on preferences (areas shown, library folder, pie hotkey)
  props.py         settings shared by Scale & Fit and Split
  popout.py        pie menu, pop-out panels, Stamp Settings dialog
  core/            units, mesh helpers, size guards, panel base
  fit/             Scale & Fit
  split/           Split for Printing and export
  stamp/           Stamp & Cut
  mold/            Mold Making
  userlib/         My Library: your printers, materials, defaults, stamps
  tutorial/        Help Videos: Live Link, callouts, recorder, video scripts
```

A new area is a folder with its own `register()`/`unregister()`, added to
`_modules` in `__init__.py`, to `prefs.AREAS` and its panel's `bench_area`.
