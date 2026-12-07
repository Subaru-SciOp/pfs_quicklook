# Working with 2D Spectral Images

This guide explains how to visualize and interact with 2D spectral images in PFS QuickLook.

## Overview

The 2D image view displays sky-subtracted spectral images from the detector. These images show the full 2D spectrum for each fiber, allowing you to assess data quality, check for instrumental issues, and verify sky subtraction quality.

## Screenshot

[![2D Spectral Images](../img/screenshot_2dimage.png)](../img/screenshot_2dimage.png)

The screenshot shows the sky-subtracted 2D images of SM1: the blue arm in full view, and the red arm zoomed in with the hover tooltip. The red lines mark the two fibers that are selected in the sidebar (see [Fiber Marks](#fiber-marks)). The [Display Range](#display-range) selector is above the images.

## Prerequisites

Before creating 2D images, you must:

1. [Load visit data](loading-data.md) first
2. Ensure the "Loaded visit" status message is displayed

## Creating 2D Images

### Step-by-Step Instructions

1. **Select Spectrograph(s)**:

   - In the sidebar, use the **Spectrograph** checkbox group to select which spectrographs you want to visualize
   - Select one or more spectrographs: SM1, SM2, SM3, or SM4
   - All spectrographs are selected by default
   - You can deselect any spectrograph you don't need
   - **Tip**: Selecting fewer spectrographs reduces processing time

2. **Set the Detector Map Overlay switch**:

   - The switch is on by default
   - When it is on, the hover tooltip also shows the Fiber ID and the wavelength of each pixel
   - The switch takes effect at the next click on "Show 2D Images"

3. **Click "Show 2D Images (Optional, Slow)" Button**:

   - Button is enabled after loading visit data, if `pfsMerged` exists for the visit
   - Application begins processing images
   - Progress indicated in status display

4. **Wait for Processing**:

   - Processing time varies based on number of selected spectrographs and arms
   - Typically 30-60 seconds for all selected spectrographs
   - Load Visit, the three plot buttons and Reset are disabled until processing ends

5. **View Results**:
   - Application automatically switches to the **2D Images** tab
   - Images appear in tabbed layout (one tab per spectrograph)

## Understanding the Layout

### Tab Organization

The 2D Images tab contains sub-tabs for each selected spectrograph:

- **SM1**: Spectrograph Module 1
- **SM2**: Spectrograph Module 2
- **SM3**: Spectrograph Module 3
- **SM4**: Spectrograph Module 4

Only tabs for selected spectrographs are shown. A selected spectrograph whose arms all have no data gets no tab. A selected spectrograph that has no image because its arms failed gets a tab that lists the error of each arm. The toast and the status display then name it, for example "Failed: SM3".

### Arm Arrangement

Within each spectrograph tab, arms are arranged **horizontally** (side-by-side):

**Typical arrangement**:

- **Blue** (b) - **Red** (r) - **NIR** (n)
  - Or: **Blue** (b) - **Medium-Red** (m) - **NIR** (n)

The application automatically determines the arrangement based on available data.

### Missing Arms

If data for certain arms is not available:

- Only existing arms are displayed (no blank placeholders)
- An informational note appears below the plots indicating which arms are missing
- Example: "Note: Medium-Red arm(s) not available for this visit"
- An arm that could not be processed is named in a note of its own, for example "Error loading Red: ..."

## Display Range

The **Display range** buttons above the SM tabs set which pixel values map to the full color range:

- **median ± 1σ / 2σ / 3σ / 5σ** (default: median ± 3σ): the range is centered on the image median and extends N sigma on each side. σ is a robust noise estimate (1.4826 × the median absolute deviation) measured separately for each image, so each arm gets its own range. Use a smaller N (for example ± 1σ) to bring out faint traces, and a larger N to keep bright features from saturating.
- **zscale**: astropy's ZScale interval.
- **minmax**: the full range from the minimum to the maximum pixel value.

All modes are linear. Changing the selection does not re-read data or resend the images: only the color limits are sent to your browser. The browser then recolors the images in the visible SM tab. This takes a fraction of a second, because each image is at screen resolution (see [Hover](#hover)).

## Fiber Marks

The 2D images mark the fibers that you select in the sidebar. Each selected fiber gets two thin red lines, one on each side of its trace. The lines run 3 pixels from the trace centre, between the neighbouring traces. When you zoom in, they stand beside the spectrum and do not cover it. In the full view the two lines merge into one red line on the trace, which shows where the fiber is. Use the marks to find a feature that you saw in a 1D spectrum on the detector.

The marks follow the selection. Choose fibers by Fiber ID, by OB Code, or in the Target Info table, and the lines appear on the images at once, without a new "Show 2D Images". Clear Selection removes them. Fibers that you select before you click "Show 2D Images" are marked when the images appear. A fiber is marked only on the arms of its own spectrograph.

The marks do not depend on the **Detector Map Overlay** switch. The switch only adds Fiber ID and Wavelength to the hover tooltip.

The marks are off when more than 100 fibers are selected, because the lines would cover the image. A note next to "Display range:" gives the number of selected fibers. The marks return when the selection is back at 100 fibers or fewer. The 1D Image marks the same fibers with ticks at its right edge. See [Fiber Marks](1d-spectra.md#fiber-marks).

## Interactive Controls

Each 2D image plot provides interactive controls through the Bokeh toolbar:

The toolbar has these tools: pan, box zoom, wheel zoom, undo, redo, reset, save, and hover. Box zoom is the active drag tool.

### Zoom

- **Box Zoom**: Click and drag to select a region to zoom into. This is the default drag tool
- **Wheel Zoom**: Scroll mouse wheel over the image to zoom in/out. If the page scrolls instead, click the image first, or click the wheel zoom button in the toolbar
- **Undo/Redo**: Step back or forward through zoom and pan changes

### Pan

- **Action**: Click the pan button in the toolbar, then drag the image
- **Use**: Move around the image to examine different regions

### Hover

- **Action**: Move mouse over the image
- **Display**: Tooltip shows:
  - X, Y pixel coordinates
  - Raw Value at that position
  - Fiber ID and Wavelength (when the detector map overlay is on)
- **Position**: The tooltip appears a short distance beside the pointer, so it does not cover the pixels that you point at
- **Drag**: The tooltip is hidden while you drag, so it does not cover the box-zoom rectangle

The images are resampled to the size of the plot, and again each time you zoom or pan, so the browser never receives the full 4k × 4k image. This changes what the tooltip shows:

- **Zoomed out** (several detector pixels under one screen pixel): Raw Value is the mean of the detector pixels under that screen pixel. NaN pixels are left out of the mean.
- **At 1:1 or closer**: Raw Value is the raw value of the detector pixel.
- **Fiber ID and Wavelength** are always those of one real detector pixel, at any zoom level. They are never averaged.

Thin features such as a single hot pixel can be averaged away while zoomed out. Zoom in to see them.

### Reset

- **Action**: Click the reset button in the toolbar
- **Effect**: Restores original view (zoom and pan)

### Save

- **Action**: Click the save button in the toolbar
- **Effect**: Downloads image as PNG file

## What to Look For

### Quality Checks

When inspecting 2D images, look for:

**Good Data Indicators**:

- ✅ Smooth, continuous spectral traces
- ✅ Uniform background after sky subtraction
- ✅ Clear emission/absorption lines
- ✅ No obvious artifacts or defects

**Potential Issues**:

- ❌ Broken or discontinuous traces (fiber problems)
- ❌ Residual sky lines (sky subtraction issues)
- ❌ Hot pixels or cosmic rays (data quality)
- ❌ Unusual patterns or artifacts (instrumental issues)
- ❌ Very faint or missing traces (pointing/guiding issues)

### Comparison Across Arms

Compare the same fibers across different arms:

- Spectral features should be consistent
- Trace quality should be similar
- Background levels should be comparable

### Comparison Across Spectrographs

Compare the same positions across different spectrographs:

- Overall quality should be similar
- Systematic differences may indicate issues

## Tips for Efficient Inspection

### Workflow for Quick Inspection

For routine quality checks:

1. Load visit data
2. Click "Show 2D Images"
3. Quickly scan all spectrograph tabs
4. Look for obvious issues or anomalies
5. If everything looks good, proceed to 1D spectra

### Workflow for Detailed Inspection

For thorough quality assessment:

1. Load visit data
2. Click "Show 2D Images"
3. Use zoom to focus on regions of interest
4. Use hover to examine pixel values and coordinates
5. Compare features across arms and spectrographs

### Multi-Window Comparison

For comparing multiple visits:

1. Open multiple browser tabs
2. Load different visits in each tab
3. Create 2D images in each tab
4. Switch between tabs to compare visually

**Note**: Each browser tab maintains independent state.

## Processing Details

### Data Processing Pipeline

When you click "Show 2D Images", the application:

1. **Retrieves data products** from Butler datastore:

   - `pfsConfig` - Fiber configuration, already read by Load Visit
   - `calexp` - Calibrated exposures
   - `detectorMap` - Detector mapping
   - `pfsArm` - Extracted 1D spectra
   - `sky1d` - 1D sky spectra
   - `fiberProfiles` - Fiber trace profiles

2. **Applies sky subtraction**:

   - Uses `sky1d` spectra
   - Reconstructs 2D sky image from fiber traces
   - Subtracts from calibrated exposure

3. **Sets the color range**:

   - Uses the **Display range** selection (default: median ± 3σ), see [Display Range](#display-range)

4. **Creates interactive plots**:
   - HoloViews Image objects with Bokeh backend
   - Configures interactive tools
   - Arranges in tabbed layout

### Parallel Processing

For performance:

- Every (spectrograph, arm) pair is one task, and all tasks run in one parallel pool
- The pool runs up to 16 tasks at once, which covers 4 spectrographs × 4 arms

## Troubleshooting

### Images Don't Appear

**Symptom**: Blank or empty 2D Images tab after plotting

**Solutions**:

1. Read the error toast ("Failed to show 2D image: ..."). If the toast names spectrographs, for example "Failed to show 2D image: SM1, SM3 (see the tabs)", the tab of each spectrograph lists the error of each arm. Otherwise the 2D Images tab shows the same error after "Error:". The Log tab does not show errors
2. Verify all required data products exist in Butler datastore
3. Read the notes below the images for arms that are missing or failed
4. Try reloading visit data and plotting again

### Very Slow Rendering

**Symptom**: Rendering takes much longer than expected

**Solutions**:

1. Deselect unneeded spectrographs before plotting
2. Check server load (contact administrator if consistently slow)
3. Check network connection to datastore

### Missing Arms

**Symptom**: Some arms don't appear in the display

**This is normal**: Not all arms may be available for every visit

- Check the informational note below plots for details
- Verify with data reduction team if arms should be available
- Missing arms do not indicate an application error

### Hover Shows No Values

**Symptom**: Hovering over image doesn't show tooltip

**Solutions**:

1. Ensure hover tool is enabled in the Bokeh toolbar. It is on by default, and clicking its button turns it off and on
2. Move mouse slowly over the image
3. Reload page if hover remains unresponsive

Fiber ID and Wavelength appear in the tooltip only if the **Detector Map Overlay** switch was on when you clicked "Show 2D Images".

### Plot Too Small/Large

**Symptom**: Images don't fit well on screen

**Solutions**:

1. Use zoom controls to adjust view
2. Adjust browser zoom level (Ctrl+Plus/Minus or Cmd+Plus/Minus)
3. Use fullscreen mode for better viewing (F11)
4. Consider monitor resolution and browser window size

## Current Limitations

### Export Functionality

The save button exports the current view as a PNG. There is no batch export, no export for automation, and no other format such as FITS. None of these is planned.

## See Also

- [Loading Data](loading-data.md) - How to load visit data
- [1D Spectra](1d-spectra.md) - Viewing 1D spectra
- [User Guide Overview](index.md) - Complete workflow
- [Troubleshooting](../troubleshooting.md) - Common issues and solutions
