# Troubleshooting Guide

This guide provides solutions to common issues you may encounter while using PFS QuickLook.

## Quick Diagnosis

### Application Won't Start

→ See [Launch Issues](#launch-issues)

### Can't Load Data

→ See [Data Loading Issues](#data-loading-issues)

### Plots Don't Appear or Look Wrong

→ See [Visualization Issues](#visualization-issues)

### Slow Performance

→ See [Performance Issues](#performance-issues)

### Interface Behaves Unexpectedly

→ See [User Interface Issues](#user-interface-issues)

---

## Launch Issues

### "Hostname mismatch" Message

**Symptom**: The launch script prints `Hostname mismatch: ...` and `Skipping application launch.`, then exits with status 0. No server starts.

**Cause**: The `PFS_APP_HOSTNAME` in `.env` doesn't match the output of `hostname -f`. The `localhost` in `.env.example` does not match it.

**Solutions**:

1. Check your current hostname:
   ```bash
   hostname -f
   ```

2. Edit `.env` file and update `PFS_APP_HOSTNAME`:
   ```bash
   vi .env
   # Update: PFS_APP_HOSTNAME=<output_from_hostname_-f>
   ```

3. Relaunch the application:
   ```bash
   bash ./launch_app.bash
   ```

**Prevention**: Always verify hostname in `.env` matches your server before launching

---

### Import Errors on Launch

**Symptom**: Python import errors when starting the application

**Common error messages**:
- `ModuleNotFoundError: No module named 'panel'`
- `ModuleNotFoundError: No module named 'holoviews'`
- `ImportError: cannot import name 'SpectrumSet'`
- `ImportError: Error importing numpy: you should not try to import numpy from its source directory`

**Solutions**:

**For Panel/HoloViews errors**:
1. Verify LSST stack is loaded:
   ```bash
   source /work/stack/loadLSST.bash
   ```

2. Verify Python packages installed:
   ```bash
   ls /work/<your_username>/lsst-stack-local-pythonlibs/panel
   ```

3. If missing, or if numpy fails to import, rebuild the userlib:
   ```bash
   bash scripts/install_userlib.bash
   ```
   The numpy error means the userlib holds a numpy built for a different Python version than the LSST stack, typically after a stack upgrade. The script installs only the packages the stack lacks, so the stack's numpy is used. See [Setup Guide](setup.md#4-install-required-python-packages).

**For PFS/LSST errors**:
1. Ensure LSST stack environment is loaded
2. Check PFS pipeline setup:
   ```bash
   setup -v pfs_pipe2d
   ```

**For persistent issues**:
- Check `LSST_PYTHON_USERLIB` in `.env` matches installation directory
- Verify launch script runs the correct Python: `which python3`
- Check launch script output for error messages

---

### Port Already in Use

**Symptom**: Error message: "Address already in use" or similar

**Cause**: Another instance of the application is already running on the same port

**Solutions**:

1. Check if application is running:
   ```bash
   ps aux | grep "panel serve"
   ```

2. Kill existing process:
   ```bash
   pkill -f "panel serve"
   ```

3. Relaunch application:
   ```bash
   bash ./launch_app.bash
   ```

**Alternative**: Change port in launch script if you need multiple instances

---

## Data Loading Issues

### No Visits Found

**Symptom**: Visit dropdown is empty and shows "No visits found", with the toast "No visits found for the specified date"

**Possible Causes & Solutions**:

**1. Wrong observation date**:
- Check configuration display in sidebar
- Verify `PFS_OBSDATE_UTC` in `.env`
- Try setting to `"TODAY"` if unsure

**2. Incorrect base collection**:
- Verify `PFS_BASE_COLLECTION` in `.env`
- Contact PFS obsproc team for correct collection name
- Collection format typically: `u/obsproc/<semester>/<date>` (e.g., `u/obsproc/s25a/20250520b`)
- The application lists the six-digit visit directories in `$PFS_DATASTORE/$PFS_BASE_COLLECTION`. If that directory does not exist, the list is empty and no error is shown

**3. No data for specified date**:
- Verify with data reduction team that data exists
- Check datastore directory for expected collections
- Try different observation date
- The application lists a visit under the UTC date on which its exposure started, as the Butler registry records it. A visit that was reprocessed on a later date stays under the date it was observed

**4. Datastore access issues**:
- Verify `PFS_DATASTORE` path in `.env` is correct
- Check you have read permissions:
  ```bash
  ls -la /work/datastore
  ```
- Contact administrator if permissions denied

**5. Initial discovery in progress**:
- While discovery runs, the dropdown shows "Loading visits..."
- When it ends, a toast says "Found N visits", or "No visits found for the specified date" when the list is empty
- If the dropdown shows "Error loading visits", the error toast "Failed to discover visits: ..." gives the reason. Reload the page to try again
- Visit discovery reads the Butler registry database. If the database cannot be reached, the toast shows the database error
- If a later refresh fails, the dropdown keeps the visits it had and an error toast appears

---

### "Load Visit" Button Doesn't Respond

**Symptom**: Clicking button has no effect

**Solutions**:

1. **Verify visit selected**: Ensure a visit is selected in dropdown. Without one, the toast "Select at least one visit." appears

2. **Check browser console** for errors:
   - Press F12 to open developer tools
   - Click Console tab
   - Look for red error messages
   - Share errors with support if found

3. **Reload browser page**:
   - Press F5 or Ctrl+R (Cmd+R on Mac)
   - Reselect visit and try again

4. **Check WebSocket connection**:
   - In browser developer tools, check Network tab
   - Look for WebSocket connection (should show "Connected")
   - If disconnected, reload page or check network connectivity

---

### Slow Data Loading

**Symptom**: Loading takes longer than expected (>10 seconds)

**Expected times**:
- Visit data loading: 1-3 seconds
- Visit discovery: usually under 1 second
- 2D image creation: 30-60 seconds for all selected spectrographs
- 1D spectra: 2-5 seconds

**Solutions**:

1. **Check network latency**:
   - Verify good network connection to server
   - VPN connections may be slower
   - Contact administrator if consistently slow

2. **Verify server not overloaded**:
   - Contact administrator to check server resources
   - Multiple concurrent users may slow performance

3. **For visit discovery**: See [Slow Visit Discovery](#slow-visit-discovery)

---

### Butler Configuration Errors

**Symptom**: Errors related to Butler, datastore, or collections

**Common messages**:
- "Cannot access datastore"
- "Collection not found"
- "Dataset type not found"

**Solutions**:

1. **Verify datastore path**:
   - Check `PFS_DATASTORE` in `.env`
   - Ensure path exists and is accessible
   - Verify permissions (should be readable by your user)

2. **Verify collection names**:
   - Check `PFS_BASE_COLLECTION` in `.env`
   - Confirm with PFS obsproc team
   - Ensure collection exists in Butler registry

3. **Check Butler manually**:
   ```bash
   butler query-collections /work/datastore
   ```
   - Look for your base collection
   - Verify subcollections exist (visit-specific)

4. **Contact data reduction team**:
   - If data should exist but isn't accessible
   - If collection names are unclear
   - If systematic Butler errors occur

---

## Visualization Issues

### 2D Images Don't Appear

**Symptom**: Blank or empty 2D Images tab after clicking "Show 2D Images (Optional, Slow)"

**Solutions**:

1. **Read the error message**:
   - A failure shows an error toast ("Failed to show 2D image: ...")
   - If the toast names spectrographs ("Failed to show 2D image: SM1, SM3 (see the tabs)"), every spectrograph that has data failed. The tab of each one lists the error of each arm
   - Otherwise the 2D Images tab shows the same error after "Error:"
   - The status display in the sidebar says "Error creating 2D plot"
   - An arm that failed is named in a note in the tab of its spectrograph ("Error loading <arm>: ...")
   - The Log tab does not show errors
   - Note specific errors for support

2. **Verify data loaded**:
   - Check status display shows "Loaded visit XXXXX"
   - Ensure you clicked "Load Visit" before "Show 2D Images"
   - If the button stays disabled after Load Visit, pfsMerged does not exist yet for the visit. Load Visit then shows the toast "Visit XXXXX found, but data reduction may still be in progress." Click **Load Visit** again later

3. **Check for missing data products**:
   - Some visits may have incomplete data
   - Look for warning messages about missing arms
   - Contact data reduction team if data expected

4. **Reload and retry**:
   - Reload browser page (F5)
   - Load visit data again
   - Retry plotting

---

### 1D Spectra Don't Appear

**Symptom**: Empty or blank 1D Spectra tab after clicking "Show 1D Spectra"

**Solutions**:

1. **Verify fiber selection**:
   - Ensure at least one fiber selected (OB Code or Fiber ID). Without one, the toast "Select at least one fiber ID." appears
   - Check that selections appear in dropdowns
   - A fiber without a spectrum in pfsMerged, such as an engineering fiber, is not plotted. A warning toast names it. If no selected fiber has a spectrum, an error toast appears
   - Try selecting different fibers

2. **Check legend visibility**:
   - Remember: Only first fiber visible by default
   - Click legend entries to show additional fibers
   - Look for muted (grayed-out) entries

3. **Check for error messages**:
   - Read the error toast ("Failed to show 1D spectra: ..."). The same text appears in the 1D Spectra tab
   - Check browser console (F12, then the Console tab)
   - Report specific errors to support

4. **Verify data exists**:
   - Check that pfsMerged data exists for visit
   - Contact data reduction team if data missing
   - Try different visit

---

### Missing Arms in 2D Images

**Symptom**: Some arms don't appear in 2D Images tab

**This is usually normal**:
- Not all arms may be available for every visit
- Data reduction may skip certain arms
- Check informational note below plots for details. A missing arm is listed as "Note: <arm> arm(s) not available for this visit", and an arm that failed as "Error loading <arm>: ..."

**When to investigate**:
- If arms expected to be available are missing
- If a spectrograph tab shows only notes and no image, or the toast and the status display say "Failed: SM<n>". The tab lists the error of each arm
- If a selected spectrograph that took data has no tab. The datastore has no data for any of its arms
- If systematic pattern across visits

**Actions**:
- Note which arms are missing
- Check with data reduction team
- Verify in data reduction logs

---

### Images Appear Corrupted or Strange

**Symptom**: Images show unusual patterns, colors, or artifacts

**Solutions**:

1. **Try different browser**:
   - Test in Chrome, Firefox, or Safari
   - Report which browsers work/don't work

2. **Check browser zoom**:
   - Reset browser zoom to 100% (Ctrl+0 or Cmd+0)
   - Extreme zoom levels may cause rendering issues

3. **Clear browser cache**:
   - Clear cache and reload page
   - Cached JavaScript may be outdated

4. **Verify data quality**:
   - Check if problem persists with different visits
   - If specific to one visit, may be data issue
   - Consult with data reduction team

---

### Hover Tooltips Don't Appear

**Symptom**: Moving mouse over plots doesn't show tooltips

**Solutions**:

1. **Enable hover tool**:
   - Check Bokeh toolbar on plot
   - The hover tool is on by default. Clicking its icon turns it off and on
   - Ensure the hover tool icon is highlighted

2. **Move mouse slowly**:
   - Tooltips may not appear with rapid movement
   - Hover over plot and pause briefly

3. **Check browser compatibility**:
   - Some browsers may have tooltip issues
   - Try different browser
   - Update browser to latest version

4. **Reload page**:
   - Press F5 to reload
   - Recreate plots
   - Try hover again

---

## Performance Issues

### Very Slow 2D Rendering

**Symptom**: 2D image rendering takes much longer than expected

**Expected times**:
- Typically 30-60 seconds for all selected spectrographs
- Time varies based on number of spectrographs and arms selected

**Solutions**:

1. **Reduce number of spectrographs**:
   - Deselect unneeded spectrographs before plotting
   - Fewer spectrographs = faster rendering

2. **Check server load**:
   - Contact administrator if consistently slow
   - Server may be under heavy load
   - Multiple concurrent users affect performance

3. **Verify network connection**:
   - Slow network to datastore affects loading
   - VPN connections may be slower
   - Test network speed

---

### Slow Visit Discovery

**Symptom**: Visit discovery takes very long (>30 seconds)

**Normal behavior**:
- Discovery and each refresh: usually under 1 second
- Occasionally several seconds (6 seconds was measured once)
- Discovery has no cache. Each refresh lists the visit directories of the base collection and asks the Butler registry database for the visits of the observation date

**Solutions**:

1. **Check the datastore file system and the registry database**:
   - A slow file system makes discovery slow
   - Test how fast `ls` lists the base collection directory
   - A registry database that answers slowly, or not at all, also delays discovery. The dropdown shows "Loading visits..." until the database answers or the connection times out, which can take about two minutes
   - Contact administrator if the file system or the database is slow

2. **Reduce refresh frequency**:
   - Edit `PFS_VISIT_REFRESH_INTERVAL` in `.env`
   - Increase interval (e.g., 600 seconds)
   - Or set to 0 to disable auto-refresh

---

### Laggy Plot Interaction

**Symptom**: Slow response to pan, zoom, or hover in plots

**Solutions**:

1. **Reduce number of plotted fibers**:
   - For 1D plots, plot fewer fibers at once
   - Mute fibers you're not examining

2. **Close other browser tabs**:
   - Free up browser memory
   - Reduce CPU usage

3. **Refresh browser page**:
   - Clear accumulated JavaScript state
   - Reload and recreate plots

4. **Update browser**:
   - Ensure latest browser version
   - Newer versions have better performance

---

## User Interface Issues

### Widget Not Updating

**Symptom**: Dropdown selections or buttons don't respond

**Solutions**:

1. **Reload browser page**:
   - Press F5 or Ctrl+R (Cmd+R on Mac)
   - Resets session state
   - Often resolves widget issues

2. **Check JavaScript errors**:
   - Open browser console (F12)
   - Look for errors
   - Share with support if found

3. **Clear browser cache**:
   - May help with persistent widget issues
   - Reload page after clearing

4. **Try different browser**:
   - Test if issue is browser-specific
   - Chrome and Firefox recommended

---

### Fiber Selection Not Syncing

**Symptom**: OB Code and Fiber ID selections don't synchronize

**Expected behavior**:
- Selecting OB Code: Fiber IDs and table checkboxes update
- Selecting Fiber ID: OB Codes and table checkboxes update
- Checking table rows: Fiber IDs and OB Codes update
- Before a visit is loaded, nothing synchronizes. After Load Visit, the Fiber ID dropdown offers only the fibers of the loaded visit

**Solutions**:

1. **Clear selections and try again**:
   - Click "Reset" button
   - Reload visit data
   - Try selecting again

2. **Reload browser page**:
   - F5 or Ctrl+R to reload
   - Load visit data
   - Test synchronization

3. **Check browser console**:
   - Press F12 and look for JavaScript errors
   - Report to support if errors found

---

### Configuration Display Wrong

**Symptom**: Configuration display shows incorrect or outdated values

**Solutions**:

1. **Reload browser page**:
   - Configuration loaded on session start
   - Reload (F5) to refresh
   - Values should update

2. **Verify server .env file**:
   - Ask administrator to check `.env` file
   - Ensure values are correct on server
   - Configuration display shows server settings, not local

3. **Check for multiple servers**:
   - Ensure you're connected to correct server
   - Verify hostname in URL matches expected server

---

### Plots Disappear Unexpectedly

**Symptom**: Plots that were visible suddenly disappear

**Causes**:
- Loading new visit data clears all plots
- Clicking Reset button clears plots
- This is expected behavior

**To preserve plots**:
- Don't load new visit until done with current plots
- Open multiple browser tabs for comparing visits
- Take screenshots before loading new data

---

### Toast Notifications Don't Appear

**Symptom**: No feedback messages (toasts) shown

**Normal behavior**:
- Toasts appear for important events (loading, errors, warnings)
- Auto-dismiss after a few seconds

**If no toasts appear**:
1. The toasts are drawn inside the page by the application. Browser notification settings do not affect them
2. Check browser console for errors
3. Reload the page
4. Functionality may still work even without toasts. The status display in the sidebar also shows the result of Load Visit and of each plot button

---

## Browser-Specific Issues

### Firefox WebGL Errors

**Symptom**: JavaScript errors related to WebGL in Firefox

**Known issue**: Firefox WebGL compatibility, especially over VPN

**Solutions**:
1. This is normal - application disables WebGL by default for compatibility
2. No action needed unless plots don't appear
3. If plots don't appear, try Chrome or Brave

---

### Safari Compatibility

**Symptom**: Issues specific to Safari browser

**Recommendations**:
- Chrome and Firefox are primary tested browsers
- Safari should work but may have minor issues
- Report Safari-specific issues to support
- Consider using Chrome/Firefox for best experience

---

## Getting Additional Help

### Before Contacting Support

Gather the following information:

1. **What you were doing**: Step-by-step actions
2. **Expected behavior**: What should have happened
3. **Actual behavior**: What actually happened
4. **Error messages**: From toasts, the status display, the plot tabs, or browser console
5. **Visit number**: If issue is visit-specific
6. **Browser**: Type and version
7. **Screenshots**: If visual issue

### Check Logs

**Application messages**:
- Every error appears in a toast. A failed Load Visit or plot also changes the status display in the sidebar, and a failed plot shows the error in its tab
- The Log tab lists the parameters of the last action that succeeded. It does not show errors
- Copy relevant messages for support

**Server log** (administrators):
- The server prints its log to the terminal or `tmux` session that runs `launch_app.bash`
- Error lines contain `ERROR`

**Browser Console**:
- Press F12 to open developer tools
- Click Console tab
- Look for red error messages
- Copy full error text and stack trace

### Contact Information

**PFS Observation Helpdesk**:
- Email: <pfs-obs-help@naoj.org>
- Provide all information gathered above

**GitHub Issues**:
- Create issue: <https://github.com/Subaru-SciOp/pfs_quicklook/issues>
- Search existing issues first
- Include detailed problem description

**Administrator**:
- Contact your local PFS QuickLook administrator
- For server-side issues (configuration, installation, etc.)

---

## See Also

- [Setup Guide](setup.md) - For installation and configuration issues
- [User Guide](user-guide/index.md) - For usage questions
- [CLAUDE.md](../CLAUDE.md) - Notes for developers: constraints, conventions, and how to run the tests
- [Roadmap (issue #133)](https://github.com/Subaru-SciOp/pfs_quicklook/issues/133) - Features that are not implemented yet
