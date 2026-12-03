# OpenRobotics X3 UAV

Published as **X3 UAV** by **OpenRobotics** on Gazebo Fuel. The revision 4 `model.config` credits **Carlos Aguero** and **Cole Biesemeyer** and is retained verbatim. Fuel identifies the model license as **Creative Commons Attribution 4.0 International (CC BY 4.0)**. [Fuel model and license metadata](https://fuel.gazebosim.org/1.0/OpenRobotics/models/X3%20UAV) · [Revision 4 file index](https://fuel.gazebosim.org/1.0/OpenRobotics/models/X3%20UAV/4/files) · [License text](https://creativecommons.org/licenses/by/4.0/legalcode)

Imported the six listed files from Fuel revision 4. The COLLADA files, PNG texture, and model config are unchanged from Fuel. The original model SDF is available at the pinned source URL. [Original revision 4 SDF](https://fuel.gazebosim.org/1.0/OpenRobotics/models/X3%20UAV/4/files/model.sdf)

## Local changes to model.sdf

- Changed visual mesh URIs from `model://x3/meshes/…` to `model://x3_uav/meshes/…` to match the local folder.
- Replaced the four legacy Gazebo Red and Blue material script references with equivalent inline SDF colors using the definitions shipped with Gazebo Sim 8.15.0.
- Verified that the imported SDF and Fuel SDF have identical XML outside the visual elements. The physical model uses the original link poses, joint definitions, collision geometry, mass, and inertia, with a total declared mass of 1.520 kg.

The included `x3.png` is referenced by `x3.dae`. The unused meshes and thumbnails listed in the Fuel archive are omitted.

## SHA-256 of the original Fuel files

```text
d6f74789441630bf189167adcea2125447efaddd3469117f3e7577a20878455a model.config
b76c085236760a42d888a7208bd1b7c6c4c5ea7bd25c344672cce54965defcf0 model.sdf
5d1d280e10e15a0e9c09dbc0da5f6b8fd94477e81fe085733921c99ea4486c95 meshes/x3.dae
82e2e08831618e3299c35b7a80a23a39742c0aa71c737116063be6b0f0143faf meshes/x3.png
3d8d39737cf6df9dfaa1cf7b05be4bac396001f53dcdb1c6af1a72cc925bf52c meshes/propeller_ccw.dae
09994038cb7fe9e8f719e9944bddd084979ddb84cb8dfc7e1dbfef2e88355e0a meshes/propeller_cw.dae
```
