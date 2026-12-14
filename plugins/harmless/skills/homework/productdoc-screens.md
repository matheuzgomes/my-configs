# Screens in the productdoc document

Read this only in a React repository. Show each screen the change touches as a `flow` of its states, rendered from the real component.

1. Run `productdoc.sh setup` once from the repository. It writes `.scratch/productdoc/.product-doc/` for the repository's stack and keeps `.scratch/` out of git; running it again changes nothing. Put what is particular to the repository in `.product-doc/local/`, which setup never touches: start-up globals in `setup.ts`, the app's own providers in `providers.tsx`, stubs for modules that reach the network in `aliases.mjs`.
2. Write the states in `<topic>/media/<Screen>.preview.tsx` with the helpers of `.product-doc/scenes.ts`, never with a hand-written `play`:

```tsx
import SignUp from '@/presentation/SignUp'
import { _userInitialData } from '@/store/user'
import { scene, screen } from '../../.product-doc/scenes'

export default screen(SignUp, {
  atoms: [[_userInitialData, { email: 'broker@example.com' }]],
  scenario: { actions: { createBrokerServerAction: async () => ({ success: true, value: {} }) } },
})

export const Empty = scene({ about: 'No requirement is met yet.', expect: 'Create your password' })

export const CreateFailed = scene({
  about: 'Firebase refuses the sign-up and the toast shows the code.',
  expect: 'E3: Could not create the account.',
  scenario: { firebase: { authError: 'auth/network-request-failed' } },
  steps: [{ type: 'Broker@2026', into: 'Password' }, { click: 'Continue' }],
})
```

   - Export names are identifiers: English, PascalCase. `about` and the flow's labels are document text, in the user's language. `expect`, `into` and `click` are the screen's own text, copied as the app shows it.
   - `type` finds the field by its label, else by its placeholder (`nth` picks one of several); `click` finds a button or link by its name and waits until it is enabled.
   - `scenario` replaces the screen's for that scene only; the stubs read it with `scenario()` from `scenes.ts`.
3. Put the states in a `flow` fence on the page, one per line, indented under the state it comes from, with the action after the colon:

````md
```flow [Creating the password]
media/SignUp.preview.tsx#Empty
  media/SignUp.preview.tsx#CreateFailed: Clicks Continue while Firebase is down
```
````

4. `productdoc.sh check` opens every state in Chromium. A state passes when its `expect` text shows up within 15 s, with no request leaving the machine and no console error from the scene. Look at the screenshots it saves in `<dir>/.check/` before you call the page done.
