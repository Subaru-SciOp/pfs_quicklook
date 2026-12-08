# Loading Visit Data

This guide explains how to load visit data into PFS QuickLook for visualization and analysis.

## Overview

Loading visit data is the first step in the QuickLook workflow. This operation retrieves the fiber configuration and prepares the application for creating 2D and 1D visualizations.

## Screenshot

[![Load Visit Interface](../img/screenshot_loadvisit.png)](../img/screenshot_loadvisit.png)

The screenshot shows the Target Info tab after a visit is loaded: the pointing information, and the target table below it. Here the table is filtered to the OB codes that contain `observatory`.

## Before You Start

### Check Configuration

Before loading data, verify the configuration display in the sidebar shows the correct settings:

- **Datastore**: Path to the Butler datastore (e.g., `/work/datastore`)
- **Base Collection**: Collection name for the observation night (e.g., `u/obsproc/s25a/20250520b`)
- **Observation Date**: The list shows the visits whose exposures started on this UTC date (e.g., `2025-05-26`). If the server is configured with `TODAY`, the sidebar shows today's UTC date

This configuration is loaded from the server's `.env` file and automatically updates when you reload your browser session. If the settings look incorrect, contact your administrator.

## Step-by-Step Instructions

### 1. Select Visit

Choose a visit from the dropdown menu:

1. Click the visit selection box at the top of the sidebar. It shows "Select a visit..." when the visit list is ready
2. A dropdown list appears showing available visits
3. Visits are sorted with **newest first** for easy access to recent observations
4. You can:
   - Scroll through the list to browse available visits
   - Type a visit number to search (e.g., typing `126714` will filter to matching visits)
5. Only one visit can be selected. Picking another visit replaces the current one

**About Visit Lists**:

- The visit list is automatically discovered when you first load the page. The dropdown shows "Loading visits..." until it is done
- Visit list automatically refreshes based on the configured interval (default: 5 minutes)
- Only visits matching the configured observation date are shown
- A visit is listed under the UTC date on which its exposure started. A visit that is reprocessed on a later date stays under the date it was observed

### 2. Load Visit Data

Once you've selected a visit:

1. Click the **"Load Visit"** button
2. The application will:
   - Retrieve the pfsConfig (fiber configuration) from the Butler datastore
   - Populate the OB Code dropdown with available observation codes
   - Enable the Show 2D Images, Show 1D Spectra, and Show 1D Spectra Image buttons, if `pfsMerged` exists for the visit
3. Watch the status display for confirmation

If `pfsMerged` does not exist yet, the toast "Visit XXXXX found, but data reduction may still be in progress." appears. The visit loads, but the three plot buttons stay disabled. Click **Load Visit** again later.

If loading fails, an error toast "Failed to load visit data: ..." appears and the status display says "Error loading data". No visit is then loaded: the Target Info tab is empty and the plot buttons are disabled.

### 3. Verify Loading Success

After loading completes, you should see:

✅ **Status message**: `Loaded visit XXXXX: N fibers, M OB codes`

- `XXXXX` is your visit number
- `N` is the total number of fibers
- `M` is the number of unique OB codes

✅ **OB Code dropdown**: Now populated with available observation codes

✅ **Fiber ID dropdown**: Now offers the fiber IDs of the loaded visit

✅ **Plot buttons**: Enabled if `pfsMerged` exists for the visit

✅ **Target Info tab**: Automatically switched to show fiber configuration table

## Understanding the Target Info Tab

After loading data, the application automatically switches to the **Target Info** tab, which displays:

### Visit Header Information

At the top of the tab, you'll see:

- **pfsDesign ID**: Design identifier, in decimal and in hexadecimal
- **RA** and **Dec**: Telescope pointing coordinates (boresight), in degrees
- **PA**: Position angle, in degrees
- **Arms**: Which spectrograph arms have data
- **Design Name**: Observation design name (if available)

### Fiber Configuration Table

An interactive table showing details for each fiber:

**Columns**:

- **Fiber ID**: Fiber identifier (1-2604)
- **Sp**: Which spectrograph module (1-4)
- **Object ID**: Object identifier
- **OB Code**: Observation code (e.g., `obj_sky`, `obj_science`)
- **RA** and **Dec**: Target coordinates
- **AB mag**, with the columns **g**, **r**, **i**, **z** and **y**: AB magnitude of the target in each band. Hover over a header to see the band of the column
  - The magnitude comes from the total flux of the target list, or from the PSF flux if there is no total flux
  - The band is taken from the filter name. Gaia BP goes into **g**, Gaia G into **r**, and Gaia RP into **i**, as in the target uploader. Any other filter goes into the band that its name starts with (for example `r2_hsc` goes into **r**). A filter whose name starts with another letter (for example `u_sdss`) is in no column
  - A cell is empty when the fiber has no flux in that band, or when the flux is not positive
  - A band that is empty for every fiber of the visit is hidden
- **Catalog ID**: Catalog identifier
- **Target Type**: Type of target
- **Fiber Status**: Fiber status (e.g., `GOOD`, `BROKENFIBER`)
- **Proposal ID**: Proposal identifier

**Table Features**:

- **Pagination**: 250 rows per page
- **Checkbox Selection**: Check rows to select fibers for 1D spectra plotting
  - Click checkboxes to select individual fibers
  - Selected rows automatically update **Fiber ID** and **OB Code** widgets in sidebar
  - Selections sync bidirectionally: changes in sidebar also update table checkboxes
- **Filtering**: Type in the box below a column header to filter by value. RA and Dec have no filter box
  - The magnitude columns take a number and keep the rows with a magnitude less than or equal to it. Type `20` to keep the targets brighter than 20. Empty cells never pass this filter
- **Visual styling**:
  - **Bold text**: SCIENCE targets with GOOD status (important targets)
  - **Bold gray**: SCIENCE targets with problematic status
  - **Gray**: SKY and FLUXSTD targets
  - **Light gray**: Other target types

**Table Controls**:

- **Select fibers**: Click checkboxes in leftmost column
- **Sort**: Click column headers to sort
- **Filter**: Use header text boxes to filter rows
- **Navigate**: Use pagination controls at bottom

## Visit Auto-Refresh

The visit list automatically refreshes at the configured interval:

- **Default**: Every 5 minutes (300 seconds)
- **Purpose**: Automatically discover new visits as they become available
- **Notification**: A toast notification ("Updating visit list...") appears when refresh begins, and another one when new visits are found
- **Background**: Refresh runs in background without blocking the UI
- **Failure**: If a refresh fails, the list keeps its visits and an error toast appears

You can continue working with loaded data while the visit list refreshes.

**Note**: The refresh interval is configured by administrators in the `.env` file. Contact your administrator if you need to adjust the frequency or disable auto-refresh.

## Current Limitations

### Single Visit Only

Only one visit can be loaded at a time.

If you load a new visit:

- Previous visit data is cleared
- All plots are removed
- Fiber selections are reset

Multi-visit stacking is not implemented and is not planned until a user asks for it.

### Visit Selection

You must manually select a visit from the dropdown. There is no automatic loading of the most recent visit when the page loads.

## Troubleshooting

### No Visits Found

**Symptom**: Visit dropdown is empty

**Possible Causes**:

1. No data for the configured observation date
2. Incorrect base collection name
3. Datastore path is incorrect

**Solutions**:

1. Check the configuration display - verify date, collection, and datastore
2. Try changing observation date (requires administrator to update `.env`)
3. Contact administrator to verify configuration
4. Check with data reduction team that data exists for the desired date

### "Load Visit" Button Doesn't Work

**Symptom**: Button click has no effect

**Solutions**:

1. Verify a visit is selected in the dropdown. Without one, the toast "Select at least one visit." appears
2. Check browser console for JavaScript errors (F12 → Console tab)
3. Try reloading the browser page
4. Check that browser WebSocket connection is active

### Slow Loading

**Symptom**: Loading takes longer than expected (>10 seconds)

**Possible Causes**:

1. Network latency to datastore
2. Large pfsConfig file
3. Server under heavy load

**Solutions**:

1. Wait patiently - first load after application restart may be slower
2. Contact administrator if consistently slow

### Wrong Configuration Displayed

**Symptom**: Configuration display shows incorrect or outdated values

**Solutions**:

1. Reload your browser page (F5 or Ctrl+R)
   - Configuration is loaded fresh on each browser session start
2. Contact administrator to verify `.env` file on server

## What Happens Next?

After successfully loading visit data, you can:

1. **View fiber configuration**: Already displayed in Target Info tab
2. **Select fibers for visualization**: Three ways to select fibers:
   - Check rows in the **Target Info** table (checkbox column)
   - Select from **OB Code** dropdown in sidebar
   - Select from **Fiber ID** dropdown in sidebar
   - All three methods sync automatically
3. **Create 2D images**: See [2D Images Guide](2d-images.md)
4. **View 1D spectra**: See [1D Spectra Guide](1d-spectra.md)

## See Also

- [User Guide Overview](index.md) - Complete workflow
- [2D Images](2d-images.md) - Next step: visualizing 2D data
- [Troubleshooting](../troubleshooting.md) - Common issues and solutions
