import { Accordion, Alert, Card, createTheme, Drawer, Modal, rem, type CSSVariablesResolver } from '@mantine/core'

// The look: flat. White cards on a pale grey ground, one blue for what matters, and no shadow, no gradient and no blur. docs/design.md
// says why; look.test.ts checks that it can be read. The components are Mantine's, and take their colours and sizes from here. What
// stands where, and the preview, are in styles.css.

const overlay = { backgroundOpacity: 0.3, color: '#252a34' }
const appears = { transition: 'fade', duration: 100 } as const // nothing slides or pops
const title = { title: { fontSize: 'var(--mantine-h2-font-size)', fontWeight: 700 } }
const cross = { 'aria-label': 'Close' } // for a screen reader: the library gives it no name

export const theme = createTheme({
  primaryColor: 'blue',
  black: '#252a34',
  colors: {
    blue: ['#eff3ff', '#dfe7ff', '#c0cfff', '#9cb3ff', '#7595ff', '#5079ff', '#3461fd', '#2850e0', '#1f41bd', '#1a3699'],
    // 1 is the ground of the page, 3 a hairline, 6 the edge of a field, 7 the second text, 9 the text itself
    gray: ['#f7f8fa', '#eff1f5', '#e4e7ee', '#d5dae4', '#b9c0cd', '#98a1b1', '#7d8596', '#545b69', '#3a404c', '#252a34']
  },
  fontSizes: { xs: rem(13), sm: rem(14), md: rem(15), lg: rem(17) },
  radius: { lg: rem(12) },
  shadows: { xl: 'none' }, // the one under a dialog
  headings: {
    textWrap: 'balance',
    sizes: {
      h1: { fontSize: rem(26), lineHeight: '1.25' },
      h2: { fontSize: rem(17), lineHeight: '1.4' },
      h3: { fontSize: rem(15), lineHeight: '1.5' }
    }
  },
  respectReducedMotion: true,
  components: {
    // 0: what opens is measured at once, to bring it into view
    Accordion: Accordion.extend({ defaultProps: { variant: 'separated', radius: 'lg', transitionDuration: 0 } }),
    Alert: Alert.extend({ defaultProps: { radius: 'lg' } }),
    Card: Card.extend({ defaultProps: { radius: 'lg' } }),
    Drawer: Drawer.extend({
      defaultProps: { padding: 'lg', overlayProps: overlay, transitionProps: appears, closeButtonProps: cross },
      styles: title
    }),
    Modal: Modal.extend({
      defaultProps: {
        padding: 'lg',
        radius: 'lg',
        centered: true,
        overlayProps: overlay,
        transitionProps: appears,
        closeButtonProps: cross
      },
      styles: title
    })
  }
})

/** Where the library's own choice is too faint: second text and what a field asks for need 4.5 to 1, as look.test.ts measures. */
export const variables: CSSVariablesResolver = () => ({
  variables: {},
  light: {
    '--mantine-color-dimmed': 'var(--mantine-color-gray-7)',
    '--mantine-color-placeholder': 'var(--mantine-color-gray-7)',
    '--mantine-color-anchor': 'var(--mantine-color-blue-7)',
    '--mantine-color-error': 'var(--mantine-color-red-9)',
    '--mantine-color-success': 'var(--mantine-color-teal-9)',
    '--mantine-color-default-border': 'var(--mantine-color-gray-3)',
    '--mantine-color-disabled': 'var(--mantine-color-gray-2)',
    '--mantine-color-disabled-color': 'var(--mantine-color-gray-6)'
  },
  dark: {}
})
