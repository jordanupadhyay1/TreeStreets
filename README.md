# TreeStreets

A QGIS 4 plugin that counts and summarizes street trees along street segments.

Each street centerline is buffered by a user-set distance, and every tree is
assigned to its single closest street segment, so no tree is counted twice.

## Output fields
- tree_count
- species_count, top_species, top_species_pct (if a species field is chosen)
- avg_<field>, median_<field> (if a size field is chosen, such as DBH)
- seg_length, tree_density (trees per user-set reference length)

## Requirements
- QGIS 4.0 or later
- Street layer in a projected CRS (for example EPSG:2272 for Philadelphia)

## Installation
Copy the `tree_streets` folder into your QGIS profile's `python/plugins` folder
and enable it in Plugins > Manage and Install Plugins.

## License
GPL v2
