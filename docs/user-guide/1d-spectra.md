# Working with 1D Spectra

This guide explains how to visualize and interact with 1D spectra in PFS QuickLook. The application provides two complementary views: a **gallery view** showing all fibers at once, and an **individual view** for detailed inspection of selected fibers.

## Overview

1D spectral visualization allows you to:

- Assess spectral quality across all fibers (gallery view)
- Examine individual fiber spectra in detail (individual view)
- Compare spectra from different fibers
- Identify spectral features and read their wavelength and flux with the hover tool
- Filter by observation code (OB Code) or fiber ID

## Prerequisites

Before viewing 1D spectra, you must:

1. [Load visit data](loading-data.md) first
2. Ensure the "Loaded visit" status message is displayed

## Two Views of 1D Spectra

### Gallery View (Show 1D Spectra Image)

Shows all fiber spectra in a single 2D image representation:

- Each horizontal row = one fiber's spectrum
- Wavelength increases from left to right
- Color intensity represents flux level
- Quick overview of all fibers simultaneously

### Individual View (Show 1D Spectra)

Shows selected fiber spectra as interactive line plots:

- Each fiber plotted with different color
- Wavelength on x-axis, flux on y-axis
- Error bands showing variance
- Detailed inspection and comparison

---

## Gallery View: 1D Image

### Screenshot

[![1D Gallery View](../img/screenshot_pfsmerged.png)](../img/screenshot_pfsmerged.png)

The screenshot shows all 1D spectra of the visit (`pfsMerged`) as one image, one row for each fiber, with the hover tooltip and the display range selector. The red ticks at the right edge mark the two fibers that are selected in the sidebar (see [Fiber Marks](#fiber-marks)).

### Creating the Gallery View

1. Click the **"Show 1D Spectra Image"** button in the sidebar
2. Wait for processing (~5-10 seconds)
3. Application automatically switches to the **1D Image** tab
4. Gallery view appears showing all fibers

**Note**: No fiber selection is required. The gallery view always shows all fibers from the `pfsMerged` file, whatever the selection in the sidebar. The selected fibers are marked at the right edge (see [Fiber Marks](#fiber-marks)). The button is disabled while `pfsMerged` does not exist for the loaded visit. If the image cannot be built, an error toast "Failed to create 1D spectra image: ..." appears.

### Understanding the Gallery Layout

The gallery view displays a 2D image where:

- **Vertical axis**: Fiber Index, the 0-based row number of the fiber in `pfsMerged` (each row is one fiber). The Fiber ID of a row is in the hover tooltip, and the plot title gives the number of fibers and the range of their Fiber IDs
- **Horizontal axis**: Wavelength (nm)
- **Color**: Flux intensity
  - Brighter colors = higher flux
  - Darker colors = lower flux
  - Color range set by the **Display range** buttons above the image (default: median ± 3σ)

### Display Range

The gallery view has the same **Display range** control as the 2D Images tab: median ± 1σ / 2σ / 3σ / 5σ, zscale, and minmax. Here the statistics are computed over the whole flux array. All modes are linear. Changing the selection sends only the color limits to the browser, so the image recolors in a fraction of a second. See [Display Range](2d-images.md#display-range) for details.

### Fiber Marks

The gallery view marks the fibers that you select in the sidebar. Each selected fiber gets a red tick with its Fiber ID at the right edge of the image. Use the ticks to see at a glance where your fibers sit among all the rows.

The marks follow the selection. Choose fibers by Fiber ID, by OB Code, or in the Target Info table, and the ticks appear at once, without a new "Show 1D Spectra Image". Clear Selection removes them. Fibers that you select before you click "Show 1D Spectra Image" are marked when the image appears. The ticks stay at their rows when you zoom or change the display range.

The labels fit up to 20 marked fibers. Above that the image shows the ticks only. The marks are off when more than 100 fibers are selected. A note next to "Display range:" gives the number of selected fibers. The marks return when the selection is back at 100 fibers or fewer. A fiber that `pfsMerged` does not hold has no row in the image, so it gets no mark.

The 2D images mark the same fibers. See [Fiber Marks](2d-images.md#fiber-marks).

### Hover

The image is drawn at screen resolution, so it stays responsive although it holds 30 to 60 million pixels. While you are zoomed out, one screen pixel covers many wavelength pixels and often several neighbouring fibers. Each screen row then shows one of those fibers, and the others are not drawn:

- **Fiber ID** is the fiber that the screen row shows.
- **Flux** is the mean of that fiber's own pixels under the screen pixel, across wavelength only. NaN pixels are ignored. Flux and Fiber ID always belong to the same fiber, so plotting that fiber in the 1D Spectra tab shows what the row showed.

To see every fiber, zoom in vertically until there is one screen row per fiber. Zoom in until one screen pixel covers one data pixel or less, and Flux is that of a single pixel.

### Interactive Controls

The gallery view provides interactive controls through the Bokeh toolbar:

The toolbar has these tools: pan, box zoom, wheel zoom, undo, redo, reset, save, and hover. Box zoom is the active drag tool.

**Pan**:

- Click the pan button in the toolbar, then drag the image
- Useful for focusing on specific wavelength regions

**Zoom**:

- Click and drag box to zoom into specific region (default drag tool)
- Scroll mouse wheel to zoom in/out. If the page scrolls instead, click the image first, or click the wheel zoom button in the toolbar
- Zoom vertically to focus on subset of fibers
- Zoom horizontally to focus on wavelength range

**Hover**:

- Move mouse over image to see tooltip
- Displays: wavelength, Fiber Index, Fiber ID, and flux value
- Helps identify specific features
- The tooltip appears a short distance beside the pointer, so it does not cover the feature that you point at
- The tooltip is hidden while you drag, so it does not cover the box-zoom rectangle

**Reset**:

- Click reset button to restore original view
- Useful after zooming/panning

### What to Look For

**Quality Indicators**:

- ✅ Continuous spectral features across fibers
- ✅ Similar overall flux levels for similar target types
- ✅ Clear spectral lines (emission or absorption)
- ✅ Smooth continuum

**Potential Issues**:

- ❌ Blank rows (missing or failed fibers)
- ❌ Unusually bright/dark fibers (processing issues)
- ❌ Discontinuities or gaps in spectra

### Use Cases

**Best for**:

- Quick overview of all fiber quality
- Identifying problematic fibers
- Spotting systematic issues
- Finding interesting spectral features across many fibers
- Initial quality assessment before detailed inspection

**Not ideal for**:

- Precise flux measurements
- Detailed line profile analysis
- Comparing specific fibers directly. Use Individual View for these tasks

---

## Individual View: Show 1D Spectra

### Screenshot

[![Individual 1D Spectra](../img/screenshot_1dspec.png)](../img/screenshot_1dspec.png)

The screenshot shows the 1D spectra of two selected fibers with the hover tooltip. The second fiber is muted, as every fiber after the first is by default. The [Binning](#binning) control is above the plot.

### Selecting Fibers

Before creating individual 1D plots, select which fibers to visualize. You have **three methods**:

#### Method 1: Select from Target Info Table

The **Target Info** tab displays a table with checkboxes:

1. Switch to the **Target Info** tab
2. Click checkboxes in the leftmost column to select fibers
3. **Fiber ID and OB Code widgets automatically update** in sidebar
4. Use table filtering to find specific fibers:
   - Filter by OB Code column to show only certain target types
   - Filter by Fiber Status to exclude broken fibers
   - Filter by Target Type to show only SCIENCE targets

**Tip**: This is the **fastest method** for selecting multiple specific fibers, especially when combined with table filtering.

#### Method 2: Select by OB Code

**OB Code** (Observation Code) identifies the type of observation or target:

Common examples:

- `<user defined ob_code>` - Science targets by PIs
- `N/A` - Other fibers including sky and fluxstd objects
- `observatoryfiller_*` - Observatory filler targets

**To select by OB Code**:

1. Click the **OB Code** dropdown in the sidebar
2. Select one or more OB codes from the list
3. **Fiber IDs and table checkboxes automatically update**

#### Method 3: Select by Fiber ID

**Fiber ID** ranges from 1 to 2604. After Load Visit, the dropdown offers only the fiber IDs of the loaded visit.

**To select by Fiber ID**:

1. Click the **Fiber ID** dropdown in the sidebar
2. Select one or more fiber IDs from the list. The list shows 20 fiber IDs at a time, so type a number to search for the others
3. **OB Codes and table checkboxes automatically update**

#### Three-way Bidirectional Synchronization

All three selection methods are **automatically linked**:

- Select in **table** → Fiber ID & OB Code widgets update
- Select **OB Code** → Fiber ID widget & table checkboxes update
- Select **Fiber ID** → OB Code widget & table checkboxes update
- Changes in any widget immediately reflect in the other two
- Manual adjustments allowed: You can add/remove selections freely in any widget

**Example Workflow**:

1. Filter Target Info table to show only `SCIENCE` targets with `GOOD` status
2. Check 5 fibers in the table using checkboxes
3. Fiber ID and OB Code widgets automatically show selected fibers
4. Manually add 2 more fiber IDs using Fiber ID dropdown
5. Table checkboxes update to show all 7 selected fibers

### Creating Individual 1D Plots

1. **Select fibers** using any of the three methods above (table checkboxes, OB Code, or Fiber ID)
2. Click **"Show 1D Spectra"** button
3. Wait for processing (~2-5 seconds)
4. Application automatically switches to the **1D Spectra** tab
5. Interactive plot appears with selected fibers

**Note**: You must select at least one fiber before plotting. Without a selection, the toast "Select at least one fiber ID." appears and nothing is plotted.

A selected fiber that has no spectrum in `pfsMerged`, such as an engineering fiber, is not plotted. A warning toast names it ("No spectrum in pfsMerged, not plotted: ..."), and the **Log** tab lists it under "fibers without a spectrum (not plotted)". If none of the selected fibers has a spectrum, an error toast appears and no plot is drawn.

### Understanding the Plot

The 1D Spectra plot shows:

**Axes**:

- **X-axis**: Wavelength (nm)
- **Y-axis**: Flux (electrons/nm)

**Data**:

- Each fiber plotted as a colored line
- Colors cycle through palette (Category10: up to 10 distinct colors)
- Error bands (shaded regions) show variance/uncertainty
- Multiple fibers overlaid for comparison

**Legend**:

- Right side of plot
- Shows each fiber as `fid=<Fiber ID>` with its color
- The hover tooltip gives the Object ID and OB Code

### Interactive Controls

**Pan**:

- Click the pan button in the toolbar, then drag the plot
- Useful for examining different wavelength regions

**Zoom**:

- **Wheel zoom**: Scroll to zoom in/out. If the page scrolls instead, click the plot first, or click the wheel zoom button in the toolbar
- **Box zoom**: Click and drag to zoom into region (default tool)
- Zoom in both x (wavelength) and y (flux) directions

**Hover**:

- Move mouse over plot to see tooltip
- Displays for each fiber:
  - Fiber ID
  - Object ID
  - OB Code
  - Wavelength
  - Flux value
- The tooltip is hidden while you drag, so it does not cover the box-zoom rectangle

**Legend Interaction** (Important!):

- **Click legend entry** to mute/unmute that fiber
- Muted fibers become faint (not completely hidden), and their error band is hidden
- Click again to restore
- **Default behavior**: Only first fiber visible, others muted
  - Click legend entries to show additional fibers
  - Prevents cluttered display with many fibers

**Other Tools**:

- **Undo/Redo**: Undo or redo zoom/pan actions
- **Reset**: Restore original view
- **Save**: Download plot as PNG image

### Binning

Faint targets are often too noisy to judge emission or absorption lines at full resolution. The **Binning (pixels)** control above the plot averages adjacent pixels to improve the signal-to-noise ratio.

- Choose **1 (none)**, **3**, **5**, or **10** pixels per bin
- The line and error band of every fiber update immediately, without rebuilding the plot
- Zoom, pan, legend mute state, and hover are preserved, so you can zoom into a line first and then increase the binning
- The selected bin size is shown in the plot title (e.g. "binned ×5") and in the **Log** tab
- The initial y-axis range is always computed from the unbinned pixels and is not changed by rebinning; use box zoom to adjust it

**Masking rule**: Pixels flagged `NO_DATA`, `SAT`, `BAD`, or `CR` in the mask, and pixels with a non-finite flux or variance, are excluded from the average. A bin with no usable pixels is left empty, so the line and the error band show a gap there. The same rule applies at bin size 1, so the gaps between arms (`NO_DATA`) and flagged pixels are never drawn.

**Bin position**: Each bin is plotted at the mean wavelength of all its pixels. The last bin may contain fewer pixels than the others.

**Error propagation**: The binned flux is the plain mean of the usable pixels. The error band uses the sum of their variances divided by the square of their number, i.e. `var_bin = Σ var_i / n²`. For pixels with equal variance, the band narrows by a factor of √N. Because binning, unlike smoothing, produces independent points, the band remains a valid ±1σ uncertainty.

### Tips for Effective Use

#### Comparing Similar Targets

To compare fibers with similar targets:

1. Select fibers using appropriate OB Code (e.g., `<user defined ob_code>`)
2. Plot the spectra
3. Click legend entries to show/hide specific fibers
4. Look for consistency in:
   - Continuum shape
   - Spectral line positions and strengths
   - Overall flux level
   - Noise characteristics

#### Identifying Outliers

To find problematic fibers:

1. Plot several fibers of the same type
2. Toggle fibers on/off using legend
3. Look for fibers that:
   - Have very different flux levels
   - Show unusual spectral features
   - Have higher noise
   - Missing wavelength ranges

#### Examining Spectral Features

To study specific features:

1. Plot relevant fibers
2. Use box zoom to focus on wavelength region of interest
3. Use hover to get exact wavelength and flux values
4. Compare feature across different fibers

#### Managing Many Fibers

When plotting many fibers:

1. Remember: Only first fiber highlighted by default
2. Click legend entries one at a time to add fibers
3. Mute fibers you're not currently examining
4. Use different OB Codes to reduce number of fibers
5. Or select specific fiber IDs for targeted comparison

## Workflow Examples

### Example 1: Quick Quality Check

**Goal**: Verify science fiber quality

1. Load visit data
2. Select OB Code: `<user defined ob_code>`
3. Click "Show 1D Spectra"
4. Toggle through fibers using legend
5. Look for obvious issues (low flux, high noise, gaps)

### Example 2: Sky Subtraction Quality

**Goal**: Compare sky and science fibers

1. Load visit data
2. Show 1D Spectra Image for overview
3. Select Fiber IDs: `sky object` and `<user defined ob_code>`
4. Click "Show 1D Spectra"
5. Toggle fibers to compare:
   - Sky fibers should show primarily sky lines
   - Science fibers should have sky lines subtracted
   - Look for residual sky lines in science fibers

### Example 3: Standard Star Check

**Goal**: Examine flux standard star spectrum

1. Load visit data
2. Select Fiber IDs: `fluxstd object`
3. Click "Show 1D Spectra"
4. Examine:
   - Smooth continuum shape
   - Expected spectral features
   - Signal-to-noise ratio
   - Wavelength coverage

## Data Processing Details

### Data Source

Individual 1D spectra are retrieved from:

- **pfsMerged** data product: Merged spectra from all arms
- Combines blue, red (or medium-resolution red), and NIR arm data
- Covers the wavelength range of all arms. Gaps between arms are flagged `NO_DATA` and are not drawn
- Includes variance information for error bands

### Flux and Variance

The plot displays:

- **Main line**: Flux measurements
- **Shaded band**: ±1σ uncertainty (from variance)
- **Units**: Electrons per nm (not flux-calibrated)

### Y-axis Range

The y-axis range is automatically calculated using:

- The flux of all plotted fibers, without pixels flagged `NO_DATA`, `SAT`, `BAD`, or `CR` and without pixels in the top 5% of variance of each fiber
- The 0.5th and the 99.9th percentile of that flux
- A margin below the 0.5th percentile of 10% of the range, and a margin above the 99.9th percentile of 50% of the range, to leave room for emission lines
- If fewer than 10 pixels remain, the minimum and maximum of all flux values

**Note**: There is no control for y-axis limits. Use box zoom or wheel zoom to change the range.

## Current Limitations

### Multi-Visit Comparison

Only a single visit can be loaded at a time. Multi-visit stacking is not implemented and is not planned until a user asks for it. To raise the signal-to-noise of a faint target within one visit, use the **Binning (pixels)** control (see [Binning](#binning)).

### Export Options

The save button exports the current view as a PNG. There is no HTML, CSV or FITS export and no batch export. None of these is planned.

### Spectral Line Tools

There is no line identification and no line measurement. A line identification overlay is not planned until a user asks for it. Line measurements, such as redshift or equivalent width, are outside the scope of a quick look.

## Troubleshooting

### "Show 1D Spectra" Button Disabled

**Symptom**: Cannot click "Show 1D Spectra" button

**Solutions**:

1. Ensure visit data is loaded first (click "Load Visit")
2. Check status display shows "Loaded visit XXXXX"
3. If the visit is loaded but the button stays disabled, `pfsMerged` does not exist yet for the visit. Load Visit then showed the toast "Visit XXXXX found, but data reduction may still be in progress." Click **Load Visit** again later

The fiber selection does not disable the button. Without a selected fiber, a click shows the toast "Select at least one fiber ID."

### No Spectra Visible

**Symptom**: Plot appears but no lines visible

**Solutions**:

1. Check legend - only first fiber visible by default
2. Click legend entries to show additional fibers
3. Check that fibers are not muted (grayed out in legend)
4. Use reset button to restore default view

### Very Noisy Spectra

**Symptom**: Spectra show high noise level

**This may be normal**:

- Some targets are intrinsically faint
- Short exposures have higher noise
- Some wavelength regions have lower sensitivity

**Check**:

1. Increase the [binning](#binning) to bring out lines in faint targets
2. Compare with other fibers of same type
3. Verify exposure time and seeing conditions
4. Check data reduction logs for issues

### Missing Wavelength Regions

**Symptom**: Gaps in spectra at certain wavelengths

**Possible causes**:

1. Gaps between arms (normal at arm boundaries)
2. Bad detector regions masked during reduction
3. Data quality issues in specific arms

**Solutions**:

1. Check 2D images for same wavelength region
2. Consult data reduction team if unexpected
3. Compare with other fibers

### Plot Performance Issues

**Symptom**: Slow or laggy plot interaction

**Solutions**:

1. Reduce number of fibers plotted
2. Close other browser tabs
3. Refresh browser page
4. Check server load with administrator

## See Also

- [Loading Data](loading-data.md) - How to load visit data
- [2D Images](2d-images.md) - Viewing 2D spectral images
- [User Guide Overview](index.md) - Complete workflow
- [Troubleshooting](../troubleshooting.md) - Common issues and solutions
