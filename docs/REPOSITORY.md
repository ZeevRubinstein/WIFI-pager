# Repository boundaries

The original workspace holds roughly 19 GB of tools, vendor downloads, intermediate layouts, prints, traces and private account records. The public repository is a curated source snapshot. Local evidence and installed tools remain available.

Versioned material includes firmware/API source, tests, current PCB/schematic files, project libraries, technical BOM/CPL data, geometry generators, authored simulation scripts and a pinned simulator patch.

Excluded material includes:

- Credentials, keys, TLS fixtures, provisioned flash/NVS, databases and packet captures.
- Supplier messages, account/order data, receipts, contact details and private handovers.
- Restricted JST CAD and its derived geometry; downloaded manufacturer models and documents whose redistribution was not established.
- Toolchains, `node_modules`, simulator checkouts, caches, generated traces and renders.
- Superseded boards/print packages and generated STL/3MF files.
- The legacy Wokwi environment, with deployment-specific configuration and an unresolved TLS issue.

`.gitignore` admits source extensions and explicitly reviewed data. New data must be intentionally admitted. Review text and binary documents for secrets, personal data and redistribution rights before publishing; ignore rules do not replace secret scans.

There is no project-wide license yet. Third-party material retains its original notices. Public visibility does not grant redistribution rights to excluded vendor assets.
