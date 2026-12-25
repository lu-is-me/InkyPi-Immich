# Dedicated Immich Plugin for InkyPi

Display photos from Immich on InkyPi, selected by album, tag, people or any combination, with captions, padding, image adjustments, and LUT-based color presets.

## 🚀 Features

- Connects to an Immich server with a Base URL and API key
- Suggests your albums, tags and people as you type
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

## Screenshots

The settings page of an earlier version; newer versions have more options:

![Settings page](immich/docs/images/immich_menu.jpg)

![Photo with a caption](immich/docs/images/zuma.png)

## 🛠️ Installation

You need a running [Immich](https://immich.app/) server that your InkyPi can reach over the network, and [InkyPi](https://github.com/fatihak/InkyPi) itself.

### 1. Create an Immich API key

In Immich, open **Account Settings > API Keys** and create a key with these permissions:

`album.read`, `tag.read`, `person.read`, `asset.read`, `asset.download`, `asset.view`

### 2. Add the key to InkyPi

Add it as `IMMICH_KEY` on the **API Keys** page of InkyPi's web interface. If your InkyPi version doesn't have that page, add this line to the `.env` file in your InkyPi directory:

```env
IMMICH_KEY=your_api_key_here
```

### 3. Install the plugin

Run this on the device InkyPi is installed on:

```bash
inkypi plugin install immich https://github.com/lu-is-me/InkyPi-Immich
```

InkyPi restarts by itself, and **Immich** then appears among the plugins.

### Updating and uninstalling

To update, run the install command again. This replaces the plugin's folder, so back up `lut.json` first if you have edited it. Your saved plugin instances are kept.

To uninstall:

```bash
inkypi plugin uninstall immich
```

## Getting started

1. Open the **Immich** plugin in InkyPi's web interface.
2. Enter the **Base URL** of your Immich server, including the port, and leave the field. The plugin checks the address and loads your albums, tags and people.
3. Add one or more conditions under **Show photos matching**.
4. Adjust the other settings if you like.
5. Click **Update Now** to show a photo right away, or **Add to Playlist** to save the settings as an instance that InkyPi shows on a schedule.

Each saved instance keeps its own settings. A new one always starts with the defaults.

## Settings

| Setting | Options | Default |
| --- | --- | --- |
| Base URL | Address of your Immich server, such as `http://192.168.1.10:2283` | Empty (required) |
| Show photos matching | Albums, tags and people, combined with AND / OR | Empty (at least one required) |
| Photo Orientation | Landscape and portrait, Match display, Landscape only, Portrait only | Landscape and portrait |
| Show Captions | On / off | Off |
| Show Location | Off, or one of the four corners | Off |
| Show Date Taken | Off, or one of the four corners, and a date format | Off |
| Location and Date Size | Small, Medium, Large | Small |
| Use Previews | On / off | Off |
| Scale to Fit | On / off | Off |
| Random Order | On / off | On |
| Background | Blur, or a color | Blur |
| Saturation, Brightness, Contrast, Sharpness | 0 to 2, where 1.0 changes nothing | 1.0 |
| Color Preset | None, or a preset from `lut.json` | None |

### Selecting photos

Each condition is an album, a tag or a person, joined to the one above it with **AND** or **OR**:

- `person A AND person B`: photos showing both (others may be in the photo too)
- `album B OR album C`: photos from either album
- `person A AND album B OR tag C`: photos of A in album B, plus all photos tagged C

**AND** is applied before **OR**, so the last example means `(person A AND album B) OR tag C`. The line below the conditions shows how they are grouped. To get `person A AND (album B OR album C)`, write it out as `person A AND album B OR person A AND album C`.

- Only people you have named in Immich (and not hidden) are available.
- A name that Immich doesn't know matches nothing. If no photos match at all, the plugin reports an error rather than showing unrelated photos.
- Selections saved with an earlier version are converted automatically.

### Display options

- **Photo Orientation**: show only landscape or only portrait photos, or **Match display** to follow the orientation set in InkyPi. Photos are judged by how they are displayed after rotation. Square photos count as both; photos whose size Immich doesn't know are skipped. If nothing fits, the plugin reports an error.
- **Scale to Fit**: when on, photos fill the whole display and the edges may be cropped. When off, the whole photo is shown and the space around it is filled with the **Background**.
- **Background**: a blurred copy of the photo or a color of your choice. Only used when **Scale to Fit** is off.
- **Random Order**: when off, photos are shown one after another by date taken, starting over at the end.
- **Show Captions**: writes the caption at the bottom left. Only text in square brackets is used, such as `[Malibu, CA]`, taken from the photo's description in Immich or else from its IPTC caption. Captions longer than 35 characters are cut off.
- **Show Location**: writes the nearest city and country into the corner you choose. The names come from Immich's reverse geocoding, so nothing is shown for photos without GPS data. Captions are at the bottom left, so choose a top corner if you use both.
- **Show Date Taken**: writes the date into the corner you choose, below the location if both share a corner. For photos without a date of their own, such as some received by messenger, Immich may use the date of the file.
- **Location and Date Size**: small, medium or large letters.
- **Use Previews**: downloads Immich's smaller preview image instead of the original. Faster, but may look slightly softer on large displays. Captions then come only from the Immich description, not from IPTC metadata.
- Edits made in Immich are shown (Immich 2.5 or newer).

### Image settings

Open **Image Settings** at the bottom of the page to find the sliders and the **Color Preset**. Choosing a preset sets the sliders to its values and locks them; choose **None** to adjust them yourself. You can edit the presets or add your own in `lut.json`.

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

- Some of the presets are based on [Inky Photo Frame ](https://github.com/mehdi7129) I highly suggest you tweak them based on your Spectra6's screen
- Speaking of sliding, this plug-in was 100% created using vibe- coding & a lot of yelling at ChatGPT.  An actual coder should take over the project to maintain it
