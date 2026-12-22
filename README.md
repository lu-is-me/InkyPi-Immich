# Dedicated Immich Plugin for InkyPi

Display photos from Immich on InkyPi, selected by album, tag, people or any combination, with captions, padding, image adjustments, and LUT-based color presets.

## 🚀 Features

- Connects to an Immich server with a Base URL and API key
- Loads album names dynamically
- Loads tag suggestions dynamically
- Select photos by album, tag, people (faces recognized by Immich), or any combination of these
- Select several people, matching photos with any of them or all of them together
- Optionally show only landscape or only portrait photos
- Optional caption overlay from:
  - IPTC image metadata
  - Immich asset description
- Image enhancement controls:
  - saturation
  - brightness
  - contrast
  - sharpness
- Color presets support via `lut.json`

## Screenshot

![screenshot](https://github.com/doowylloh88/InkyPi-Immich/blob/main/immich/docs/images/immich_menu.jpg)

![screenshot](https://github.com/doowylloh88/InkyPi-Immich/blob/main/immich/docs/images/zuma.png)

## 🛠️ Installation

1.  Install [Immich](https://pimylifeup.com/raspberry-pi-immich/)
2. Set your Immich API key in the environment / .env file :
```env
IMMICH_KEY=your_api_key_here
```
   The API key needs these permissions: `album.read`, `tag.read`, `person.read`, `asset.read`, `asset.download`, `asset.view`

3. Install the plugin using the InkyPi CLI, providing the plugin ID & GitHub repository URL:

```bash
inkypi plugin install immich https://github.com/doowylloh88/immich
```

## How it works

1.  Enter your Immich Base URL
    
2.  The plugin validates the URL and loads available albums & tags
    
3.  Select an album, a tag, one or more people, or a combination (at least one is required)
    
4.  With several people, choose **Any of them** or **All together**
    
5.  Optionally enable captions
    
6.  Optionally choose a LUT / color preset from the drop-down
    
7.  The plugin fetches an image, processes it, and returns it for display

### Selecting photos

- Photos must match every field you fill in. Leave the album blank to search all photos.
- Pick a name in the **People** field to add it, and click a name to remove it again.
- **Any of them** shows photos with at least one of the people; **All together** only shows photos with everyone in them (others may be in the photo too).
- Only people you have named in Immich (and not hidden) are available.
- If no photos match the people, the plugin reports an error rather than showing unrelated photos.
- If a tag matches nothing, it is ignored when an album or person is also selected. A tag on its own reports an error.

### Other options

- **Photo Orientation**: show only landscape or only portrait photos, judged by how they are displayed after rotation. Square photos count as both; photos whose size Immich doesn't know are skipped. If nothing fits, the plugin reports an error.
- **Random Order**: when off, photos are shown one after another by date taken, starting over at the end.
- **Use Previews**: downloads Immich's smaller preview image instead of the original. Faster, but may look slightly softer on large displays. Captions then come only from the Immich description, not from IPTC metadata.
- Edits made in Immich are shown (Immich 2.5 or newer).

## Caveats

- To be recognized, the caption text must contain square brackets
	- ```[Malibu, CA] ```
- Captions / Keywords and tags can be entered either in Immich or using your favorite photo editor (IPTC)
- The LUTs or more like color presets can be edited in the lut.json file
- Some of the presets are based on [Inky Photo Frame ](https://github.com/mehdi7129) I highly suggest you tweak them based on your Spectra6's screen
- The sliders for saturation, brightness, etc. will carry over to the main settings screen, but they will not be saved. I haven’t found a way around that yet. They also do not seem to affect other modules
- Speaking of sliding, this plug-in was 100% created using vibe- coding & a lot of yelling at ChatGPT.  An actual coder should take over the project to maintain it
