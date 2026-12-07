# Setup Guide for Administrators

This guide provides detailed installation and configuration instructions for PFS QuickLook administrators.

## Prerequisites

You need to have access to one of PFSA servers to run this app. Also, you need a proper configuration file for database access. Please ask Moritani-san, Yabe-san, or other relevant PFS obsproc team members for the configuration file.

## Installation Steps

### 1. Activate LSST Stack Environment

```bash
source /work/stack/loadLSST.bash
setup -v pfs_pipe2d
```

This loads the LSST Science Pipelines environment and the PFS pipeline, which provide the core data processing libraries required by PFS QuickLook. The current stack (`/work/stack` → `stack-2026-02-10`, `lsst-scipipe-12.1.0`) runs Python 3.13.

### 2. Clone the Repository

```bash
git clone https://github.com/Subaru-SciOp/pfs_quicklook.git
cd pfs_quicklook
```

### 3. Choose a Directory for Additional Python Packages

The LSST stack doesn't include all packages required for the web interface (Panel, HoloViews, etc.). They are installed into a separate directory, the *userlib*, which the launch script adds to `PYTHONPATH`. A typical location is:

```text
/work/<your_username>/lsst-stack-local-pythonlibs
```

Replace `<your_username>` with your actual username. The install script in the next step creates the directory.

### 4. Install Required Python Packages

```bash
bash scripts/install_userlib.bash /work/<your_username>/lsst-stack-local-pythonlibs
```

The script loads the LSST stack itself, so it can run from a fresh shell. It:

1. Installs `requirements.txt` with the stack's Python (`pip install --target`), pinning every package the stack already provides to the stack's version.
2. Removes those stack-provided packages (numpy, scipy, matplotlib, ...) from the userlib, leaving only what the stack lacks.
3. Builds the new userlib next to the target and swaps it in. An existing userlib is kept as `<dir>.bak-YYYYmmddHHMMSS`; delete it once the app runs.
4. Checks that `numpy` does not load from the new userlib, and prints the version and location of `numpy`, `panel`, `param`, `bokeh`, `holoviews`, and `datashader`. Check in that output that `panel` comes from the userlib.

Do not run `pip install --target ... -r requirements.txt` directly. That copies numpy and other compiled packages into the userlib, where they shadow the stack's own copies. After a stack upgrade to a new Python version, those copies fail to import (see [Import Errors](#import-errors)).

Once `LSST_PYTHON_USERLIB` is set in `.env` (step 5), the directory argument can be omitted.

The required packages include:
- `panel` (1.11.2 or newer, below 2.0) - Web framework for the application
- `param` (2.5.0 or newer, below 3.0) - Parameter library that Panel and HoloViews build on
- `holoviews` - Interactive visualization library
- `bokeh` - Plotting backend
- `datashader` - Fast rasterization for large datasets
- `watchfiles` - Auto-reload support for development
- `loguru` - Logging framework
- `joblib` - Parallel processing
- `python-dotenv` - Environment configuration

### 5. Configure Environment Variables

Create and configure the `.env` file:

```bash
cp .env.example .env
vi .env  # or use nano, emacs, etc.
```

Edit the following variables in the `.env` file:

```bash
# Datastore directory to fetch reduced data
PFS_DATASTORE="/work/datastore"

# Name of the base collection for the reduction
# This should be the collection name for the night you want to observe
# Example: u/obsproc/s25a/20250520b
PFS_BASE_COLLECTION="<collection_name_for_the_night>"

# Observation date to be considered
# Format: YYYY-MM-DD (e.g., 2025-05-26) or "TODAY" (automatically uses today's UTC date)
# Only single date is allowed
PFS_OBSDATE_UTC="TODAY"

# Auto-refresh interval for visit list (in seconds)
# Set to 0 to disable auto-refresh
# Default: 300 seconds (5 minutes)
PFS_VISIT_REFRESH_INTERVAL=300

# Hostname to run the app
# Full hostname can be obtained by running `hostname -f` command
# This is required for proper WebSocket configuration
PFS_APP_HOSTNAME=<your_server_hostname>

# Location of additional Python packages
# This directory is built by scripts/install_userlib.bash
LSST_PYTHON_USERLIB="/work/<your_username>/lsst-stack-local-pythonlibs"
```

#### Configuration Details

**PFS_DATASTORE**
- Path to the Butler datastore containing reduced PFS data
- Typically `/work/datastore` on PFSA servers
- Must be accessible from the server running the application

**PFS_BASE_COLLECTION**
- Base collection name for the observation night
- Format typically: `u/obsproc/<semester>/<date>` (e.g., `u/obsproc/s25a/20250520b`)
- The application lists the six-digit visit directories in `$PFS_DATASTORE/$PFS_BASE_COLLECTION`. If that directory does not exist, the visit list is empty
- Contact the PFS obsproc team for the correct collection name

**PFS_OBSDATE_UTC**
- Filters visits by observation date (UTC). The filter is always on
- Special value `"TODAY"` automatically uses current UTC date (recommended)
- If the variable is unset or empty, the application also uses the current UTC date
- Can also specify explicit date: `"2025-05-26"`
- Only visits matching this date will be shown in the visit list
- The date of a visit is the UTC date on which its exposure started, from the `visit` records of the Butler registry. A visit that is reprocessed on a later date stays under the date it was observed
- A visit directory that the registry does not know is not listed

**PFS_VISIT_REFRESH_INTERVAL**
- How often to check for new visits (in seconds)
- Default: 300 seconds (5 minutes)
- Set to 0 to disable automatic refresh
- Shorter intervals provide more up-to-date visit list but increase server load
- Recommended: 300-600 seconds for production use

**PFS_APP_HOSTNAME**
- Full hostname of the server running the application
- Required for WebSocket origin validation
- Get your hostname with: `hostname -f`
- Must equal the output of `hostname -f` on the server. The `localhost` in `.env.example` does not match it
- If the value does not match, the launch script prints `Hostname mismatch: ...` and `Skipping application launch.`, then exits with status 0 without starting the server
- Prevents accidental launches on wrong server

**LSST_PYTHON_USERLIB**
- Path to the userlib built in step 4
- Contains Panel and other dependencies not in LSST stack
- Added to PYTHONPATH by launch script
- Default target of `scripts/install_userlib.bash`

#### Configuration Reload

The application reads `.env` again each time a browser session starts, that is, on each page load or reload. A changed value of `PFS_DATASTORE`, `PFS_BASE_COLLECTION`, `PFS_OBSDATE_UTC`, or `PFS_VISIT_REFRESH_INTERVAL` applies to the sessions that start after the change. You do not need to restart the server. The application does not read `PFS_APP_HOSTNAME` or `LSST_PYTHON_USERLIB`. The launch script reads them, so a change to them needs a restart.

A key that you delete from `.env` keeps its old value until you restart the server. The launch script exports every key of `.env` into the server's environment, and a reload sets only the keys that `.env` still contains. To change a value without a restart, edit the value. Do not delete the line.

### 6. Launch the Application

It's recommended to run the application inside a `tmux` session so it continues running after you disconnect:

```bash
# Start a tmux session (optional but recommended)
tmux new -s pfs_quicklook

# Launch the application
bash ./launch_app.bash

# Detach from tmux: Ctrl+B, then D
# Reattach later: tmux attach -t pfs_quicklook
```

**Tip**: For more tmux commands and shortcuts, see the [tmux cheatsheet](https://tmuxcheatsheet.com/).

The launch script automatically:
1. Validates hostname matches `PFS_APP_HOSTNAME`
2. Loads LSST environment
3. Sets up PFS pipeline packages
4. Configures Python path for additional packages
5. Selects deployment mode (development or production)
6. Launches Panel server with appropriate settings

#### Deployment Modes

**Production Mode** (default):
```bash
bash ./launch_app.bash
# or explicitly:
bash ./launch_app.bash production
```
- Port: 5106
- Multi-threaded (`--num-threads 8`) for concurrent users
- No auto-reload (stable for production)
- Access: `http://<your_server_hostname>:5106/quicklook/app`

**Development Mode**:
```bash
bash ./launch_app.bash dev
```
- Port: 5206
- Auto-reload on code changes (`--dev` flag)
- Single-threaded
- Access: `http://<your_server_hostname>:5206/quicklook/app`

### 7. Access the Application

Once launched, access the application from your web browser:

**Production mode** (default):
```
http://<your_server_hostname>:5106/quicklook/app
```

**Development mode**:
```
http://<your_server_hostname>:5206/quicklook/app
```

Replace `<your_server_hostname>` with the actual hostname configured in `.env`.

## Post-Installation

### Verify Installation

1. Check that the application loads without errors
2. Verify configuration display in sidebar shows correct values
3. Confirm that the visit list populates
4. Test loading a visit and creating plots

### Regular Maintenance

- **Update `.env`** as needed for different observation nights (change `PFS_BASE_COLLECTION`)
- **Monitor application logs** for errors or performance issues
- **Update dependencies** periodically, and always after the LSST stack is upgraded: re-run `bash scripts/install_userlib.bash`, then restart the application
- **Check disk space** in datastore and temp directories

### Updating the Application

```bash
cd /path/to/pfs_quicklook
git pull
# Rebuild the userlib if requirements.txt changed or the LSST stack was upgraded
bash scripts/install_userlib.bash
# Restart the application
```

## Troubleshooting Installation Issues

### "Hostname mismatch" Message

**Symptom**: The launch script prints `Hostname mismatch: ...` and `Skipping application launch.`, then exits with status 0. No server starts.

**Solution**:
1. Check current hostname: `hostname -f`
2. Update `PFS_APP_HOSTNAME` in `.env` to match
3. Relaunch application

### Import Errors

**Symptom**: Python import errors when launching, for example `ImportError: Error importing numpy: you should not try to import numpy from its source directory`

**Cause**: The userlib holds its own copy of numpy (or another compiled package) built for a different Python version than the current LSST stack. This happens after a stack upgrade when the userlib was installed with plain `pip install --target`.

**Solution**:
1. Verify LSST stack is loaded: `source /work/stack/loadLSST.bash`
2. Check Python path includes custom library: `echo $PYTHONPATH`
3. Rebuild the userlib: `bash scripts/install_userlib.bash`

### Butler Configuration Errors

**Symptom**: "Cannot access datastore" or similar Butler errors

**Solution**:
1. Verify `PFS_DATASTORE` path exists and is accessible
2. Check `PFS_BASE_COLLECTION` is correct (ask PFS obsproc team)
3. Ensure you have read permissions for datastore directory
4. Test Butler access manually using `butler` command-line tool

### Package Installation Fails

**Symptom**: `scripts/install_userlib.bash` fails with permission errors

**Solution**:
1. Do NOT use `sudo` - should install to user directory only
2. Check that the target directory and its parent are writable by your user (the script creates `<dir>.new` and `<dir>.bak-*` next to it)
3. Check the script's first lines of output: `Python:` should point into the LSST stack

### Port Already in Use

**Symptom**: "Address already in use" error on launch

**Solution**:
1. Check if application is already running: `ps aux | grep panel`
2. Kill existing process: `pkill -f "panel serve"`
3. Or use different port by modifying launch script
4. Ensure firewall allows traffic on chosen port

## Performance Tuning

### For High-Traffic Scenarios

If you expect many concurrent users:

1. **Increase thread count** in production mode. Edit the `MODE_ARGS` line of the production branch in [launch_app.bash](../launch_app.bash):
   ```bash
   MODE_ARGS=(--num-threads 16)  # default is 8
   ```

2. **Adjust auto-refresh interval** in `.env`:
   ```bash
   PFS_VISIT_REFRESH_INTERVAL=600  # Reduce frequency for lower load
   ```

3. **Monitor server resources**:
   - CPU usage (`top` or `htop`)
   - Memory usage
   - Network bandwidth

### For Slow Visit Discovery

If visit discovery takes too long:

Visit discovery lists the visit directories in `$PFS_DATASTORE/$PFS_BASE_COLLECTION`. Then it asks the Butler registry which visits started on the observation date. It has no cache, so each refresh does the same work. For a base collection of 903 visits, one discovery takes about 0.2 s.

1. **Check the response time** of the datastore file system, for example with `time ls <PFS_DATASTORE>/<PFS_BASE_COLLECTION>`, using the two values from `.env`
2. **Reduce collection size** by using night-specific collections

## See Also

- [User Guide](user-guide/index.md) - How to use the application
- [Troubleshooting](troubleshooting.md) - Common issues and solutions
- [CLAUDE.md](../CLAUDE.md) - Notes for developers: constraints, conventions, and how to run the tests
