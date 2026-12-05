## [0.1.48] - 2026-11-29

### Blender
- **Publish Crowd USD**: a new **FX** department in the MonoFX tab (picked from the `NN_fx` folder, or with the switch) publishes crowds made of Geometry Nodes schools. Select the schools, press **PUBLISH CROWD USD**: the poses are exported once and each school becomes a USD PointInstancer with its instances per frame, in `<dept>/publish/vNNN/<name>_publish.usd` with its textures. sh011's crowd comes out at 1,485 prims and 55 MB, with 756 fish at any frame; File > Export > USD made 34,022 prims with every frame's fish showing at once. The confirm box shows the schools, frame range and file, and asks before overwriting (the old file is kept as `.bak`). The open scene is left as it was.

### Shared / tests
- Crowd USD publish: tests for paths, names, axes and the composed stage (`tests/test_crowd_usd_cache.py`, hython); notes in `docs/architecture/crowd_usd_publish.md`.