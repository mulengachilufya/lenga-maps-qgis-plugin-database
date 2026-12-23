# Lenga Maps for QGIS

Africa-focused datasets for climate, environment, water, agriculture, and geology.

## Install

Requires QGIS 3.40 or newer in the 3.x or 4.x series, an internet connection, and a free Lenga Maps account. You can create it in the plugin.

1. Download `lenga-maps-qgis-1.2.0.zip` from the [GitHub release](https://github.com/mulengachilufya/lenga-maps-qgis-plugin-database/releases/latest).
2. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**. Select the ZIP and click **Install Plugin**.
3. Open **Plugins → Lenga Maps → Lenga Maps** and sign in or create an account. The plugin connects to [Lenga Maps](https://www.lengamaps.com).

If you installed a test build earlier, the first launch switches a saved local demo URL to the production site. Sign in with your Lenga Maps account.

## Choose and download a dataset

1. Search the catalog and select a dataset. Choose a country to narrow its files.
2. Use **Dataset details** where available for the same coverage notes and source credits shown on the website. Available PDF reports and Africa-wide bundles appear in the file list.
3. Select a file and click **Download and add**. Choose where to save it. Supported rasters and vectors open in the project, and PDF reports save to disk. Keep ZIP archives with the project if your layers use them.

Every dataset is free, with no download limit, and new datasets appear in the plugin as soon as they are on the website. To try it, open **Administrative boundaries**, select a Zambia file, and check that it appears in the Layers panel after downloading.

## Accounts and privacy

The plugin sends signup details to Lenga Maps over HTTPS. To restore a sign-in, it saves a refresh token using Windows Data Protection, macOS Keychain, or Linux Secret Service through libsecret. Sign out in the plugin to remove the saved sign-in. If secure storage is unavailable, the session lasts while QGIS is open. See the [Lenga Maps Privacy Policy](https://www.lengamaps.com/privacy).

## Licence and support

The plugin source is licensed under the GNU General Public License, version 2 or any later version. The licence text is in [LICENSE](LICENSE). Dataset use is subject to the applicable [Lenga Maps terms](https://www.lengamaps.com/terms).

Report plugin problems in the [issue tracker](https://github.com/mulengachilufya/lenga-maps-qgis-plugin-database/issues).
