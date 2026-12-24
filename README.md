# Lenga Maps for QGIS

Download free African GIS data without leaving QGIS: climate, environment, water, agriculture and geology, for all 54 countries.

## Install

You need QGIS 3.40 or newer, an internet connection and a free Lenga Maps account. You can make the account inside the plugin.

1. Download the plugin ZIP from the [latest release](https://github.com/mulengachilufya/lenga-maps-qgis-plugin-database/releases/latest).
2. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**. Select the ZIP and click **Install Plugin**.
3. Open **Plugins → Lenga Maps → Lenga Maps** and sign in or create an account. The plugin connects to [Lenga Maps](https://www.lengamaps.com).

## Choose and download a dataset

1. Search the catalog and select a dataset. Choose a country to narrow its files.
2. **Dataset details** shows the coverage notes and source credits from the website. PDF reports and Africa-wide files are in the file list too.
3. Select a file and click **Download and add**. Choose where to save it. Rasters and vectors open in your project, and PDFs are saved to disk. If a layer opens from a ZIP, keep that ZIP with the project.

Every dataset is free, with no download limit, and new datasets appear in the plugin as soon as they are on the website. For a quick test, open **Administrative boundaries**, pick a Zambia file and look for it in the Layers panel.

## Accounts and privacy

The plugin sends your signup details to Lenga Maps over HTTPS. To keep you signed in, it saves a refresh token with Windows Data Protection, macOS Keychain, or Linux Secret Service through libsecret. Sign out in the plugin to remove the saved sign-in. If your computer has no secure storage, you stay signed in only while QGIS is open. See the [Lenga Maps Privacy Policy](https://www.lengamaps.com/privacy).

## Licence and support

The plugin's code is under the GNU General Public License, version 2 or later (see [LICENSE](LICENSE)). The data has its own licences. Credit Lenga Maps and the source, using the credit line on the [licence page](https://www.lengamaps.com/licence).

If something breaks, tell me in the [issue tracker](https://github.com/mulengachilufya/lenga-maps-qgis-plugin-database/issues).
