import { createFileRoute } from '@tanstack/react-router'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Alert, AlertDescription } from '@/components/ui/alert'

export const Route = createFileRoute('/')({ component: Ingest })

type Report = {
  ok: boolean
  applied: boolean
  file: string
  source_mapping: string
  error?: string
  message?: string
  known_sources?: string[]
  clean: { rows_in: number; kept: number; processed: number; dropped: number; dropped_by_reason: Record<string, number> }
  match: { people: number; matched: number; new: number; review: number; by: Record<string, number>; company_via_person_link: number; review_examples: { name: string; reason: string }[] }
  enrich: { classified: number; by_lookup_table: number; by_model: number; model: string | null }
  domains: { learned: number; refused_shared: number; refused_examples: string[] }
  screen: { eligible: number; suppressed: number; by_reason: Record<string, number>; campaign_state_feed: boolean; stale_days: number }
  write: { companies_created: number; companies_updated: number; people_created: number; people_updated: number; skipped_review: number; blank_fields_filled: Record<string, number>; failures: string[] }
  queue: { queued: number; already_present: number; top_segments: Record<string, number> }
  pending_writes: number
}
type Status =
  | { state: 'queued' | 'running'; step?: string; steps?: string[]; seconds?: number; filename?: string }
  | { state: 'done'; report: Report; seconds: number; filename: string }
  | { state: 'error'; error: string; seconds: number; filename: string }

const PW_KEY = 'gtm-ingest-pw'

function Ingest() {
  const [pw, setPw] = useState(() => sessionStorage.getItem(PW_KEY) ?? '')
  const [authed, setAuthed] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [job, setJob] = useState<string | null>(null)
  const [status, setStatus] = useState<Status | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const poll = useRef<number | null>(null)

  const api = useCallback(
    async (path: string, init?: RequestInit) => {
      const r = await fetch(path, {
        ...init,
        headers: { 'content-type': 'application/json', 'x-auth': pw, ...(init?.headers ?? {}) },
      })
      if (r.status === 401) {
        sessionStorage.removeItem(PW_KEY)
        setAuthed(false)
        throw new Error('Wrong password')
      }
      const body = await r.json()
      if (!r.ok) throw new Error(body?.error ?? `request failed (${r.status})`)
      return body
    },
    [pw],
  )

  // Poll only while a job is actually in flight; stop the moment it settles.
  useEffect(() => {
    if (!job) return
    const tick = async () => {
      try {
        const s: Status = await api(`/api/status?job=${job}`)
        setStatus(s)
        if (s.state === 'done' || s.state === 'error') {
          if (poll.current) window.clearInterval(poll.current)
          poll.current = null
          setBusy(false)
        }
      } catch (e) {
        setError((e as Error).message)
      }
    }
    void tick()
    poll.current = window.setInterval(tick, 4000)
    return () => {
      if (poll.current) window.clearInterval(poll.current)
    }
  }, [job, api])

  async function start(apply: boolean) {
    setError(null)
    setBusy(true)
    try {
      if (apply) {
        // Re-run the same file with writes on, rather than replaying a stale
        // report — the CRM may have moved since the dry run.
        if (!job) throw new Error('nothing to apply')
        setStatus({ state: 'queued' })
        await api('/api/run', {
          method: 'POST',
          body: JSON.stringify({ job, apply: true, filename: file?.name ?? 'upload.csv' }),
        })
        return
      }
      if (!file) throw new Error('choose a file first')
      const { job: id, url } = await api('/api/presign', { method: 'POST', body: '{}' })
      const put = await fetch(url, {
        method: 'PUT',
        headers: { 'content-type': 'text/csv' },
        body: file,
      })
      if (!put.ok) throw new Error(`upload failed (${put.status})`)
      setStatus({ state: 'queued' })
      setJob(id)
      await api('/api/run', {
        method: 'POST',
        body: JSON.stringify({ job: id, apply: false, filename: file.name }),
      })
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  function reset() {
    setFile(null)
    setJob(null)
    setStatus(null)
    setError(null)
    setBusy(false)
  }

  if (!authed) {
    return (
      <Shell>
        <Card className="mx-auto max-w-sm">
          <CardHeader><CardTitle>Sign in</CardTitle></CardHeader>
          <CardContent>
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault()
                sessionStorage.setItem(PW_KEY, pw)
                setAuthed(true)
              }}
            >
              <input
                type="password"
                autoFocus
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                placeholder="Password"
                className="h-10 rounded-md border border-neutral-300 bg-white px-3 text-sm outline-none focus:border-[#1B7FE8] dark:border-neutral-700 dark:bg-neutral-900"
              />
              <Button type="submit" disabled={!pw}>Continue</Button>
            </form>
          </CardContent>
        </Card>
      </Shell>
    )
  }

  const report = status?.state === 'done' ? status.report : null
  const running = status?.state === 'queued' || status?.state === 'running'

  return (
    <Shell>
      {error && (
        <Alert className="mb-6 border-red-300 bg-red-50 dark:border-red-900 dark:bg-red-950">
          <AlertDescription className="text-red-800 dark:text-red-200">{error}</AlertDescription>
        </Alert>
      )}

      {!job && (
        <label
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragging(false)
            const f = e.dataTransfer.files?.[0]
            if (f) setFile(f)
          }}
          className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-16 transition-colors ${
            dragging ? 'border-[#1B7FE8] bg-[#E8F1FD] dark:bg-[#12243A]' : 'border-neutral-300 dark:border-neutral-700'
          }`}
        >
          <input
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <div className="text-base font-medium">
            {file ? file.name : 'Drop a lead CSV here'}
          </div>
          <div className="text-sm text-neutral-500">
            {file ? `${(file.size / 1024 / 1024).toFixed(1)} MB — click Analyse` : 'or click to choose'}
          </div>
        </label>
      )}

      {file && !job && (
        <div className="mt-6 flex gap-3">
          <Button onClick={() => start(false)} disabled={busy}>
            {busy ? 'Starting…' : 'Analyse'}
          </Button>
          <Button variant="ghost" onClick={reset}>Clear</Button>
        </div>
      )}

      {running && (
        <Card className="mt-2">
          <CardContent className="py-8">
            <div className="flex items-center gap-3">
              <span className="h-2 w-2 animate-pulse rounded-full bg-[#1B7FE8]" />
              <span className="font-medium">
                {status.state === 'queued' ? 'Queued' : (status.step ?? 'Working')}
              </span>
              <span className="ml-auto text-sm tabular-nums text-neutral-500">
                {status.seconds ?? 0}s
              </span>
            </div>
            <p className="mt-3 text-sm text-neutral-500">
              A full file indexes ~21,000 companies and ~37,000 people. Around three minutes.
            </p>
          </CardContent>
        </Card>
      )}

      {status?.state === 'error' && (
        <Alert className="border-red-300 bg-red-50 dark:border-red-900 dark:bg-red-950">
          <AlertDescription>
            <div className="font-medium text-red-800 dark:text-red-200">Run failed</div>
            <pre className="mt-2 overflow-x-auto text-xs text-red-700 dark:text-red-300">{status.error}</pre>
            <Button variant="outline" className="mt-4" onClick={reset}>Start over</Button>
          </AlertDescription>
        </Alert>
      )}

      {report && <ReportView report={report} onApply={() => start(true)} onReset={reset} busy={busy} />}
    </Shell>
  )
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-[#F0F0EF] text-[#111418] dark:bg-[#0E1319] dark:text-[#EDF1F5]">
      <header className="mx-auto flex max-w-4xl items-baseline gap-4 px-6 pt-10 pb-8">
        <span className="text-xl font-semibold tracking-tight">nairon<span className="text-[#1B7FE8]">.</span></span>
        <span className="h-4 w-px bg-neutral-300 dark:bg-neutral-700" />
        <h1 className="text-lg font-medium">Lead ingest</h1>
      </header>
      <main className="mx-auto max-w-4xl px-6 pb-24">{children}</main>
    </div>
  )
}

function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: 'accent' | 'muted' }) {
  return (
    <div>
      <div className={`text-2xl font-semibold tabular-nums ${tone === 'accent' ? 'text-[#1B7FE8]' : tone === 'muted' ? 'text-neutral-400' : ''}`}>
        {value}
      </div>
      <div className="text-xs text-neutral-500">{label}</div>
    </div>
  )
}

function Rows({ data }: { data: Record<string, number> }) {
  const entries = Object.entries(data)
  if (!entries.length) return <p className="text-sm text-neutral-500">None.</p>
  return (
    <div className="flex flex-col gap-1.5">
      {entries.map(([k, v]) => (
        <div key={k} className="flex items-baseline gap-3 text-sm">
          <span className="w-12 shrink-0 text-right font-medium tabular-nums">{v}</span>
          <span className="text-neutral-600 dark:text-neutral-400">{k}</span>
        </div>
      ))}
    </div>
  )
}

function ReportView({
  report, onApply, onReset, busy,
}: { report: Report; onApply: () => void; onReset: () => void; busy: boolean }) {
  if (!report.ok) {
    return (
      <Alert className="border-amber-300 bg-amber-50 dark:border-amber-900 dark:bg-amber-950">
        <AlertDescription>
          <div className="font-medium">{report.message}</div>
          <p className="mt-2 text-sm">Known sources: {report.known_sources?.join(', ')}</p>
          <Button variant="outline" className="mt-4" onClick={onReset}>Start over</Button>
        </AlertDescription>
      </Alert>
    )
  }
  const w = report.write
  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-3">
        <Badge variant={report.applied ? 'default' : 'secondary'}>
          {report.applied ? 'Applied to Attio' : 'Dry run — nothing written'}
        </Badge>
        <span className="text-sm text-neutral-500">{report.file} · mapped as {report.source_mapping}</span>
      </div>

      <Card>
        <CardHeader><CardTitle className="text-base">Summary</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat label="rows in file" value={report.clean.rows_in} />
          <Stat label="matched to people" value={report.match.matched} />
          <Stat label="eligible to contact" value={report.screen.eligible} tone="accent" />
          <Stat label="need review" value={report.match.review} tone={report.match.review ? undefined : 'muted'} />
        </CardContent>
      </Card>

      <div className="grid gap-5 sm:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-base">Matching</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-4">
            <Rows data={report.match.by} />
            {report.match.company_via_person_link > 0 && (
              <p className="text-sm text-neutral-600 dark:text-neutral-400">
                <span className="font-medium">{report.match.company_via_person_link}</span> companies matched via the
                person's existing employer rather than by domain — these would otherwise have been created twice.
              </p>
            )}
            {report.domains.learned > 0 && (
              <p className="text-sm text-neutral-600 dark:text-neutral-400">
                Learned <span className="font-medium">{report.domains.learned}</span> alternate domains
                {report.domains.refused_shared > 0 && (
                  <>, refused {report.domains.refused_shared} shared brand domains</>
                )}.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">Classification</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-3">
            <Rows data={{
              'by lookup table (no model call)': report.enrich.by_lookup_table,
              ...(report.enrich.by_model ? { [`by model (${report.enrich.model})`]: report.enrich.by_model } : {}),
            }} />
            <p className="text-sm text-neutral-500">
              Titles resolve deterministically first; a model only sees what the table couldn't answer.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">Why people were held back</CardTitle></CardHeader>
          <CardContent><Rows data={report.screen.by_reason} /></CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">What would change</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-3">
            <Rows data={{
              'companies created': w.companies_created,
              'companies updated': w.companies_updated,
              'people created': w.people_created,
              'people updated': w.people_updated,
              'skipped, need review': w.skipped_review,
            }} />
            {Object.keys(w.blank_fields_filled).length > 0 && (
              <>
                <div className="mt-1 text-xs font-medium uppercase tracking-wide text-neutral-500">
                  blank fields filled
                </div>
                <Rows data={w.blank_fields_filled} />
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {Object.keys(report.queue.top_segments).length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              Campaign queue — {report.queue.queued} people
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="mb-3 text-sm text-neutral-500">
              Grouped by routing segment. A campaign is chosen per segment, never per person.
            </p>
            <Rows data={report.queue.top_segments} />
          </CardContent>
        </Card>
      )}

      {report.match.review_examples.length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-base">Never auto-merged</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-2">
            {report.match.review_examples.map((r, i) => (
              <div key={i} className="text-sm">
                <span className="font-medium">{r.name}</span>
                <span className="ml-2 text-neutral-500">{r.reason}</span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-3 pt-2">
        {!report.applied ? (
          <>
            <Button onClick={onApply} disabled={busy || report.pending_writes === 0}>
              {busy ? 'Applying…' : `Apply ${report.pending_writes} changes to Attio`}
            </Button>
            <Button variant="ghost" onClick={onReset}>Start over</Button>
            <span className="text-sm text-neutral-500">
              Nothing has been written yet.
            </span>
          </>
        ) : (
          <>
            <Button variant="outline" onClick={onReset}>Ingest another file</Button>
            <span className="text-sm text-neutral-500">
              {report.queue.queued} people are on the Campaign queue in Attio for your review.
            </span>
          </>
        )}
      </div>
    </div>
  )
}
