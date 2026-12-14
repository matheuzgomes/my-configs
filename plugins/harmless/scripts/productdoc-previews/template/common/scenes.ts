// Helpers that let a productdoc preview scene be written as data.
// The play function types with the userEvent and canvas it receives and marks
// document.body when the scene reaches its expected text.

import type { ComponentType } from 'react'
import type { Meta, StoryObj } from '@storybook/react'
import { expect, waitFor, within } from 'storybook/test'

/** One interaction: type into a labelled or placeholder field, or click a button or link. */
export type Step =
  | { type: string; into: string; nth?: number; clear?: boolean }
  | { click: string }

/** A scene: what it shows, the text that proves it was reached, and the steps to get there. */
export type SceneSpec = { about: string; expect: string; scenario?: Record<string, unknown>; steps?: Step[] }

/** Setup shared by every scene of one screen: seeded atoms and the default scenario. */
export type ScreenSetup = { atoms?: Array<[unknown, unknown]>; scenario?: Record<string, unknown> }

type PlayContext = Parameters<NonNullable<StoryObj['play']>>[0]
type Canvas = PlayContext['canvas']

const WAIT_MS = 5000

let current: Record<string, unknown> = {}

/** Returns the scenario the stubs read while a scene runs. */
export function scenario(): Record<string, unknown> {
  return current
}

/** Replaces the scenario the stubs read while a scene runs. */
export function setScenario(next: Record<string, unknown>): void {
  current = next
}

/** Builds the Meta of a screen, with its atoms and scenario under the productdoc parameter. */
export function screen<C extends ComponentType<any>>(component: C, setup: ScreenSetup = {}): Meta<C> {
  return {
    component,
    parameters: { productdoc: { atoms: setup.atoms ?? [], scenario: setup.scenario ?? {} } },
  }
}

/** Builds a story from a scene spec: its description, and a play that runs the steps and checks the expected text. */
export function scene(spec: SceneSpec): StoryObj {
  return {
    parameters: { docs: { description: { story: spec.about } } },
    play: async (context) => {
      delete document.body.dataset.productdocReached
      delete document.body.dataset.productdocFailed
      setScenario({ ...(context.parameters.productdoc?.scenario ?? {}), ...(spec.scenario ?? {}) })
      try {
        for (const step of spec.steps ?? []) await runStep(step, context.canvas, context.userEvent)
        await waitFor(() => within(document.body).getAllByText(spec.expect, { exact: false }), { timeout: WAIT_MS })
        document.body.dataset.productdocReached = context.name
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        document.body.dataset.productdocFailed = ('did not reach "' + spec.expect + '": ' + message).slice(0, 200)
        throw new Error('did not reach "' + spec.expect + '"')
      }
    },
  }
}

type UserEvent = PlayContext['userEvent']

async function runStep(step: Step, canvas: Canvas, userEvent: UserEvent): Promise<void> {
  if ('click' in step) {
    const element = canvas.queryByRole('button', { name: step.click }) ?? canvas.getByRole('link', { name: step.click })
    await waitFor(() => expect(element).toBeEnabled(), { timeout: WAIT_MS })
    await userEvent.click(element)
    return
  }
  const labelled = canvas.queryAllByLabelText(step.into)
  const fields = labelled.length > 0 ? labelled : canvas.getAllByPlaceholderText(step.into)
  const field = fields[step.nth ?? 0]
  if (step.clear) await userEvent.clear(field)
  await userEvent.type(field, step.type.replace(/[{[]/g, (char) => char + char))
}
