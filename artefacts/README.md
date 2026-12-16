# Build artefacts (generated, not committed)

Scratch output for builds and release preparation: compiled ABIs, standard-JSON input, bytecode, app builds, coverage and gas reports. Everything here except this README is gitignored.

A release copies the files it needs into `releases/<version>/artefacts/` and records their checksums there. CI uploads its own copies as workflow artefacts.
