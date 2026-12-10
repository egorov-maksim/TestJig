/**
 * SmartWing theme: Neutral with a blue accent, so links (such as a wing's serial number),
 * the selected tab, switches and primary buttons read as clickable instead of black,
 * and a purple `ifs` button for Copy for IFS.
 */
import {defineTheme, type TokenValue} from '@astryxdesign/core/theme';
import {neutralPalettes, neutralTheme} from '@astryxdesign/theme-neutral';

const {blue, purple, white} = neutralPalettes;

const accent: TokenValue = [blue.light[45], blue.dark[75]];

export const smartwingTheme = defineTheme({
  name: 'smartwing',
  extends: neutralTheme,
  localTokens: {
    '--astryx-theme-smartwing-color-ifs': [purple.light[40], purple.dark[75]],
    '--astryx-theme-smartwing-color-on-ifs': [white, purple.dark[5]],
  },
  tokens: {
    '--color-accent': accent,
    '--color-text-accent': accent,
    '--color-icon-accent': accent,
    '--color-accent-muted': [blue.light[90], blue.dark[25]],
    '--color-on-accent': [white, blue.dark[5]],
  },
  components: {
    button: {
      'variant:ifs': {
        backgroundColor: 'var(--astryx-theme-smartwing-color-ifs)',
        color: 'var(--astryx-theme-smartwing-color-on-ifs)',
      },
    },
  },
});

export default smartwingTheme;
