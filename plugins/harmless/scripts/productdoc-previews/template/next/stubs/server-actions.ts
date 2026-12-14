// Stub that answers a server action with the answer the scene gives for it in the scenario.
import { scenario } from '../scenes'

export async function serverAction(name: string, args: unknown[]): Promise<unknown> {
  const answer = scenario().actions?.[name]
  if (!answer) throw new Error(`productdoc preview: the story gives no answer for the server action ${name}`)
  return answer(...args)
}
