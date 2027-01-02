import { MantineProvider } from '@mantine/core'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { listen } from './claude'
import { theme, variables } from './theme'
import '@mantine/core/styles.layer.css' // in a layer of its own, so that styles.css always wins
import './styles.css'

// an iPhone shows :active, what a finger presses, only where something listens for touches
document.addEventListener('touchstart', () => {}, { passive: true })

// with the keyboard, the browser brings only the cursor of a text field into view, and that under the steps: this goes by the margin of the whole field
document.addEventListener('focusin', ({ target }) => {
  if (target instanceof HTMLTextAreaElement && !target.matches(':hover')) target.scrollIntoView({ block: 'nearest' })
})

// no StrictMode: it mounts twice in dev, and a <video> can be wired to the sound preview once in its life
createRoot(document.getElementById('root')!).render(
  <MantineProvider theme={theme} cssVariablesResolver={variables} forceColorScheme="light">
    <App />
  </MantineProvider>
)

listen()
