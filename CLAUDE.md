# PFS QuickLook

A Panel web application that shows 2D images and 1D spectra from the PFS (Prime Focus Spectrograph) pipeline, so that observers can check the data during the night. MIT License, see [LICENSE](LICENSE).

This file holds what the code does not say. For what the app does, read the user guide in [docs/user-guide/](docs/user-guide/). For a function, read its docstring. Do not copy line counts, signatures, widget defaults or file listings into this file. They go out of date.

## Modules

- `app.py`: widgets, callbacks, session state, layout. `panel serve` runs it once for each browser session.
- `quicklook_core.py`: Butler access, visit discovery, 2D image building, 1D plots. Needs the LSST stack.
- `display_range.py`, `screen_resolution.py`, `spectrum_binning.py`: display statistics, screen-resolution views, binning. They do not import the LSST stack.
- `version.py`: version string from Git tags.
- `scripts/install_userlib.bash`, `scripts/stack_dists.py`: build the directory of extra Python packages.
- `legacy/`: the Jupyter notebook that the app replaced.

## Run and test

The app and its tests need the LSST stack's Python. Use that `python`, not `uv`.

```bash
source /work/stack/loadLSST.bash
setup pfs_pipe2d
export PYTHONPATH="$LSST_PYTHON_USERLIB:$PYTHONPATH"   # the value from .env
python -m pytest tests -q
```

`tests/test_app_callbacks.py` runs `app.py` in a fake Bokeh session and calls its callbacks. No server and no real data are needed. Use it for every change to a callback. The tests that need the stack skip themselves without it.

Launch with `bash launch_app.bash` (production, port 5106, `--num-threads 8`) or `bash launch_app.bash dev` (port 5206, `--dev` auto-reload). The URL is `http://<PFS_APP_HOSTNAME>:<port>/quicklook`. The script exits without an error when the host name differs from `PFS_APP_HOSTNAME`.

For a test server, run `python -m panel serve app.py --port <free port>` and open `http://localhost:<port>/app`. Panel accepts only the `localhost:<port>` websocket origin by default.

## Configuration

`.env` (see [.env.example](.env.example)) is read at every session start.

| Variable | Meaning |
|---|---|
| `PFS_DATASTORE` | Butler datastore path |
| `PFS_BASE_COLLECTION` | Base collection. The collection of a visit is `<base>/<visit>` |
| `PFS_OBSDATE_UTC` | `YYYY-MM-DD`, or `TODAY` for the UTC date at session start |
| `PFS_VISIT_REFRESH_INTERVAL` | Seconds between visit list refreshes. 0 turns the refresh off |
| `PFS_APP_HOSTNAME` | Host that may run the app. Also the websocket origin |
| `LSST_PYTHON_USERLIB` | Directory of the packages that the stack lacks |

`launch_app.bash` exports `.env` into the server's environment, and a reload does not unset variables. A key deleted from `.env` keeps its old value until the server restarts.

## Extra packages (userlib)

Build the userlib with `bash scripts/install_userlib.bash`, and rebuild it after every stack upgrade. Do not run `pip install --target "$LSST_PYTHON_USERLIB" -r requirements.txt`. That copies numpy and other compiled packages into the userlib, where they shadow the stack's own. After the stack moved to Python 3.13, a userlib with a Python 3.12 numpy broke every import (`Error importing numpy: you should not try to import numpy from its source directory`).

## Constraints that the code cannot show

### Sessions and threads

- `app.py` runs once for each session, so its module-level widgets belong to one session. Session data lives in `pn.state.curdoc.session_context.app_state` (`get_session_state()`). Do not put session data in `pn.state.cache`, which all sessions share.
- With `--num-threads`, callbacks and watchers run on worker threads. A write to a Bokeh model from a watcher needs `pn.io.unlocked()`.
- Bokeh clears the globals of the app module when a session ends. Code that can run after that, such as a background thread or an `on_session_destroyed` hook, must not use module-level names. `discover_visits_in_thread` takes everything as arguments for this reason.
- Bokeh removes the periodic callbacks of a session when it destroys the session. No cleanup hook is needed. Panel ignores the return value of a periodic callback, so returning `False` does not stop it.
- A thread hands a result to its session with `doc.add_next_tick_callback`. On the document of an ended session that call raises `AttributeError`.

### Butler

- A live `Butler` holds one PostgreSQL connection to the registry until it is garbage collected. Do not keep Butlers in the session state or in a cache (#116).
- Do not call `queryCollections` to find visits. It reads every collection of the repository (8.8 s for 64,615 collections) and slows the other threads (#105). Visit discovery lists the directories of `<datastore>/<base collection>` instead.
- The PFS Butler has no `exposure` dimension, and the registry has no observation time. The date of a visit comes from the newest timestamp directory `<visit>/YYYYMMDDThhmmssZ`.
- A dataset that a visit does not have raises `lsst.daf.butler.DatasetNotFoundError`. Test for the exception type, not for the message text.
- The 2D images are built in joblib worker processes. What a worker returns must pickle, each worker opens its own Butler, and HoloViews objects are built in the main process.

### Display

- Images go to the browser as raw float32 values at screen resolution, with a linear color mapper. The range selector changes the limits of the Bokeh color mapper and sends no image data. A re-render resets the limits, so the `on_mapper` plot hook applies the selector's value on every render.
- WebGL is off (`hv.renderer("bokeh").webgl = False`). Firefox over VPN fails with `(regl) invalid width`. Chrome works with WebGL, but the app cannot choose the browser.
- `app.py` patches Panel's notification script. Panel 1.5.5 to at least 1.11.2 does not declare the loop variable, so the timer of an older toast dismisses the newest one. Delete the patch when a Panel release fixes it.

## Conventions

- Code, comments, documentation, commit messages, issues and pull requests are in English.
- Every function has a NumPy-style docstring. A comment states a constraint or a reason. It does not repeat the code.
- Commit subjects look like `fix: <what changed> (#<issue>)`, with `feat`, `fix`, `refactor`, `test` or `docs`.
- A change to a callback comes with a test in `tests/test_app_callbacks.py`. For a refactoring, write the test against the old code first.
- The version comes from Git tags (`git describe --tags --match "v*" --always --dirty`). A release is a new tag `vMAJOR.MINOR.PATCH`. No file holds the version. Without Git, `APP_VERSION` is used.

## Not implemented

Export, multi-visit stacking and the other open ideas are listed in #133.

## Contact

PFS Observation Helpdesk: <pfs-obs-help@naoj.org>. Issues: <https://github.com/Subaru-SciOp/pfs_quicklook/issues>.
