# Chinook Music Store — Catalog Guide

- The Chinook catalog organizes music into **Artists**, **Albums**, **Tracks**, **Genres**, and **MediaTypes**.
- Curated **Playlists** group tracks across genres via the `PlaylistTrack` junction table.
- Standard single tracks are priced at $0.99, while TV show episodes and longer video media are priced at $1.99.
- Track duration is stored in milliseconds (`Milliseconds`) and file size in bytes (`Bytes`).
