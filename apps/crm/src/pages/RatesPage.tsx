import { useState } from 'react'
import { Alert, Button, Input, Modal, Segmented, Skeleton, Table } from 'antd'
import { toast } from 'sonner'
import { PageHeader } from '@digigold/web-common/components/PageHeader.tsx'
import { Card } from '@digigold/web-common/components/ui/Card.tsx'
import { Badge } from '@digigold/web-common/components/ui/Badge.tsx'
import { useAuth } from '../providers/authContext.ts'
import {
  useCurrentRatesQuery,
  useRateHistoryQuery,
  useSetBuyingPausedMutation,
} from '../store/api/goldApi.ts'
import type { GoldRate, Purity } from '../api/types.ts'
import { usePagination } from '@digigold/web-common/hooks/usePagination.ts'
import { errorMessage } from '@digigold/web-common/utils/errors.ts'
import { formatDateTime, formatInr, formatPct } from '@digigold/web-common/utils/format.ts'

const PURITIES: Purity[] = ['22K', '24K']

export default function RatesPage() {
  const { can } = useAuth()
  const { data: current, isLoading } = useCurrentRatesQuery(undefined, { pollingInterval: 60_000 })
  const [historyPurity, setHistoryPurity] = useState<Purity | 'all'>('all')
  const { params, pagination } = usePagination()
  const history = useRateHistoryQuery({
    ...params,
    purity: historyPurity === 'all' ? undefined : historyPurity,
  })
  const [setPaused, { isLoading: pausing }] = useSetBuyingPausedMutation()
  const [pauseReason, setPauseReason] = useState('')
  const [pauseOpen, setPauseOpen] = useState(false)

  const togglePause = async (paused: boolean) => {
    try {
      await setPaused({ paused, reason: pauseReason || undefined }).unwrap()
      toast.success(paused ? 'Buying paused for customers' : 'Buying reopened for customers')
      setPauseOpen(false)
      setPauseReason('')
    } catch (e) {
      toast.error(errorMessage(e))
    }
  }

  const columns = [
    { title: 'Updated', dataIndex: 'created_at', render: formatDateTime },
    { title: 'Purity', dataIndex: 'purity' },
    {
      title: 'Base price',
      dataIndex: 'base_price_per_gram',
      align: 'right' as const,
      render: (v: string | null) => (v ? formatInr(v) : '—'),
    },
    {
      title: 'GST (3%)',
      dataIndex: 'gst_amount_per_gram',
      align: 'right' as const,
      render: (v: string | null) => (v ? formatInr(v) : '—'),
    },
    {
      title: 'Final price',
      dataIndex: 'rate_per_gram',
      align: 'right' as const,
      render: (v: string) => <span className="font-semibold">{formatInr(v)}</span>,
    },
    {
      title: 'City',
      dataIndex: 'city',
      render: (v: string | null) => (v ? <span className="capitalize">{v}</span> : '—'),
    },
    {
      title: 'Change',
      dataIndex: 'change_pct',
      align: 'right' as const,
      render: (v: string | null, r: GoldRate) => (
        <span className={r.large_change_confirmed ? 'text-amber-600 font-medium' : ''}>
          {v === null ? '—' : formatPct(v)}
        </span>
      ),
    },
  ]

  return (
    <>
      <PageHeader
        title="Gold rate"
        description={
          current
            ? `Daily live rates synced automatically for ${current.rate_city} (final price includes 3% GST).`
            : 'Daily live rates synced automatically (final price includes 3% GST).'
        }
        actions={
          can('rates:edit') &&
          current &&
          (current.buying_paused ? (
            <Button type="primary" loading={pausing} onClick={() => togglePause(false)}>
              Reopen buying
            </Button>
          ) : (
            <Button danger onClick={() => setPauseOpen(true)}>
              Pause buying
            </Button>
          ))
        }
      />

      {isLoading || !current ? (
        <Skeleton active />
      ) : (
        <>
          {!current.buying_open && (
            <Alert
              className="mb-6 crm-stagger"
              type="warning"
              showIcon
              title="Customers cannot buy gold right now"
              description={current.reason}
            />
          )}
          <div className="grid gap-4 md:grid-cols-2 mb-6">
            {PURITIES.map((p, idx) => {
              const rate = current.rates[p] as GoldRate | null | undefined
              const isScheme = p === current.scheme_purity
              return (
                <div key={p} className={`crm-stagger crm-delay-${idx + 1}`}>
                  <Card
                    hoverable
                    className={`h-full relative overflow-hidden ${isScheme ? 'border-primary-300/70! dark:border-primary-700/50!' : ''
                      }`}
                  >
                    {isScheme && (
                      <div
                        aria-hidden
                        className="absolute inset-x-0 top-0 h-[3px]"
                        style={{
                          background:
                            'linear-gradient(90deg, transparent 0%, var(--brand-primary) 50%, transparent 100%)',
                        }}
                      />
                    )}
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs uppercase tracking-[0.16em] font-semibold text-[var(--crm-muted)]">
                        {p} per gram · Final price
                      </span>
                      <div className="flex items-center gap-1.5">
                        {rate?.source === 'nebula' && <Badge variant="success">Live</Badge>}
                        {isScheme && <Badge>Scheme purity</Badge>}
                      </div>
                    </div>
                    <div className="font-display text-4xl font-semibold tabular-nums mt-3 text-[var(--crm-ink)]">
                      {rate ? formatInr(rate.rate_per_gram) : 'Not set'}
                    </div>
                    {rate && (rate.base_price_per_gram || rate.gst_amount_per_gram) && (
                      <div className="mt-3 pt-3 border-t border-[var(--crm-border-subtle)] grid grid-cols-2 gap-3 text-sm tabular-nums">
                        <div>
                          <div className="text-xs text-[var(--crm-muted)]">Base price</div>
                          <div className="font-medium text-[var(--crm-ink)]">
                            {rate.base_price_per_gram ? formatInr(rate.base_price_per_gram) : '—'}
                          </div>
                        </div>
                        <div>
                          <div className="text-xs text-[var(--crm-muted)]">GST (3%)</div>
                          <div className="font-medium text-[var(--crm-ink)]">
                            {rate.gst_amount_per_gram ? formatInr(rate.gst_amount_per_gram) : '—'}
                          </div>
                        </div>
                      </div>
                    )}
                    <div className="text-xs text-[var(--crm-muted)] mt-3">
                      {rate
                        ? `Updated ${formatDateTime(rate.created_at)}${rate.city ? ` · ${rate.city}` : ''}`
                        : 'No rate synced yet'}
                    </div>
                  </Card>
                </div>
              )
            })}
          </div>
        </>
      )}

      <Card className="p-0! crm-stagger crm-delay-3">
        <div className="flex items-center justify-between p-4 border-b border-[var(--crm-border-subtle)]">
          <h3 className="m-0 text-base font-semibold text-[var(--crm-ink)]">Rate history</h3>
          <Segmented
            value={historyPurity}
            onChange={(v) => setHistoryPurity(v as Purity | 'all')}
            options={[
              { label: 'All', value: 'all' },
              ...PURITIES.map((p) => ({ label: p, value: p })),
            ]}
          />
        </div>
        <Table<GoldRate>
          rowKey="id"
          size="middle"
          columns={columns}
          dataSource={history.data?.items}
          loading={history.isFetching}
          pagination={pagination(history.data?.total)}
          scroll={{ x: 720 }}
        />
      </Card>

      <Modal
        title="Pause buying for all customers?"
        open={pauseOpen}
        okText="Pause buying"
        okButtonProps={{ danger: true, loading: pausing }}
        onOk={() => togglePause(true)}
        onCancel={() => setPauseOpen(false)}
      >
        <p>Customers will see the reason below in the app until you reopen buying.</p>
        <Input.TextArea
          rows={3}
          maxLength={200}
          value={pauseReason}
          onChange={(e) => setPauseReason(e.target.value)}
          placeholder="e.g. Rates are changing quickly; buying reopens shortly."
        />
      </Modal>
    </>
  )
}
