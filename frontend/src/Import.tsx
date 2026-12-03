import { Button, TextArea, TextField, toast } from '@heroui/react'
import { useState } from 'react'

import { api, type Profile } from './api'

/** Online there is no folder for an AI to write to, so its answers are pasted here. The interview is in setup/interview.md. */
export default function Import({ onFilled }: { onFilled: (p: Profile) => void }) {
  const [answer, setAnswer] = useState('')
  const [busy, setBusy] = useState(false)
  const fill = async () => {
    setBusy(true)
    try {
      onFilled(await api.answers(answer))
      setAnswer('')
    } catch (e) {
      toast.danger((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div>
      <TextField value={answer} onChange={setAnswer} aria-label="Your AI's last message" fullWidth>
        <TextArea rows={3} variant="secondary" placeholder="Paste your AI's last message" className="max-h-60" />
      </TextField>
      <Button className="mt-3" variant="secondary" isDisabled={!answer.trim() || busy} onPress={fill}>
        Fill in my settings
      </Button>
    </div>
  )
}
