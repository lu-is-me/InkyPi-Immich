# Dedicated Immich Plugin for InkyPi

Display photos from Immich on InkyPi, selected by album, tag, people or any combination, with captions, padding, image adjustments, and LUT-based color presets.

## 🚀 Features

- Connects to an Immich server with a Base URL and API key
- Loads album names dynamically
- Loads tag suggestions dynamically
- Select photos by albums, tags and people (faces recognized by Immich), combined freely with AND / OR
- Optionally show only landscape or only portrait photos
- Optional caption overlay from:
  - IPTC image metadata
  - Immich asset description
- Optional location (nearest city and country) and date taken in the corners of the image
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
    
3.  Add one or more conditions: an album, a tag or a person
    
4.  Choose **AND** or **OR** between the conditions
    
5.  Optionally enable captions
    
6.  Optionally choose a LUT / color preset from the drop-down
    
7.  The plugin fetches an image, processes it, and returns it for display

### Selecting photos

Each condition is an album, a tag or a person, joined to the one above it with **AND** or **OR**:

- `person A AND person B`: photos showing both (others may be in the photo too)
- `album B OR album C`: photos from either album
- `person A AND album B OR tag C`: photos of A in album B, plus all photos tagged C

**AND** is applied before **OR**, so the last example means `(person A AND album B) OR tag C`. The line below the conditions shows how they are grouped. To get `person A AND (album B OR album C)`, write it out as `person A AND album B OR person A AND album C`.

- Only people you have named in Immich (and not hidden) are available.
- A name that Immich doesn't know matches nothing. If no photos match at all, the plugin reports an error rather than showing unrelated photos.
- Selections saved with an earlier version are converted automatically.

### Other options

- **Photo Orientation**: show only landscape or only portrait photos, or **Match display** to follow the orientation set in InkyPi. Photos are judged by how they are displayed after rotation. Square photos count as both; photos whose size Immich doesn't know are skipped. If nothing fits, the plugin reports an error.
- **Random Order**: when off, photos are shown one after another by date taken, starting over at the end.
- **Show Location**: writes the nearest city and country into the corner you choose. The names come from Immich's reverse geocoding, so nothing is shown for photos without GPS data. Captions are at the bottom left, so choose a top corner if you use both.
- **Show Date Taken**: writes the date into the corner you choose, below the location if both share a corner. For photos without a date of their own, such as some received by messenger, Immich may use the date of the file.
- **Location and Date Size**: small, medium or large letters.
- **Use Previews**: downloads Immich's smaller preview image instead of the original. Faster, but may look slightly softer on large displays. Captions then come only from the Immich description, not from IPTC metadata.
- Edits made in Immich are shown (Immich 2.5 or newer).

### Best results on Spectra 6 displays

- Choose the **Spectra 6 Photo** color preset. It evens out the exposure of each photo, keeps detail in the highlights and dithers only once, using colors close to the real inks.
- In InkyPi's own settings, set saturation, brightness, contrast and sharpness to 1.0. InkyPi applies them on top of this plugin's adjustments, which can undo the clean dithering. Earlier versions of this plugin overwrote these settings, so check them once after updating.
- To fine-tune the preset, edit `spectra_photo` in `lut.json`:
  - `auto_tone`: strength of the exposure correction, from 0 (off) to 1
  - `sliders`: saturation, brightness, contrast and sharpness
  - `palette`: how the inks look on your panel
  - `compress`: 1 maps white to the panel's white, to keep detail in the highlights
  - `boost`: 0 turns off the extra contrast and saturation that palette presets otherwise add

Presets with a palette are made for Pimoroni's Spectra 6 displays. On other displays, colors may be dithered twice.

## Caveats

- To be recognized, the caption text must contain square brackets
	- ```[Malibu, CA] ```
- Captions / Keywords and tags can be entered either in Immich or using your favorite photo editor (IPTC)
- The LUTs or more like color presets can be edited in the lut.json file
- Some of the presets are based on [Inky Photo Frame ](https://github.com/mehdi7129) I highly suggest you tweak them based on your Spectra6's screen
- Speaking of sliding, this plug-in was 100% created using vibe- coding & a lot of yelling at ChatGPT.  An actual coder should take over the project to maintain it
