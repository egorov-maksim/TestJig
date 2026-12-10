// Built from the Astryx `table-page` template (Copyright (c) Meta Platforms, Inc. and affiliates).

/**
 * Latest SmartWing tests, newest first, across both jigs.
 *
 * The data comes from the Flask app's `/api/tests` (app.py), which runs the
 * same query, PASS/FAIL rule and warnings as the server-rendered home page.
 * Serials link to the React detail page (test-detail.tsx). Search is by serial and runs on the server, over the whole history; the
 * "Failed" toggle and column sorting act on the page of tests already loaded.
 *
 * Types and fetchers are in ../api.ts.
 *
 * Kept from the template: one `visible` array feeds the table and every figure
 * under it; facts about the whole page (jig sync status) sit above the table
 * in a MetadataList rather than as repeated columns; outer cells sit flush via
 * `useFlushEdges`; per-row detail is a hover card attached to the row.
 */

import {useCallback, useEffect, useMemo, useRef, useState} from 'react';

import {
  HStack,
  Layout,
  LayoutContent,
  StackItem,
  VStack,
} from '@astryxdesign/core/Layout';
import {Heading, Text} from '@astryxdesign/core/Text';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {Divider} from '@astryxdesign/core/Divider';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {useHoverCard} from '@astryxdesign/core/HoverCard';
import {useToast} from '@astryxdesign/core/Toast';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {Spinner} from '@astryxdesign/core/Spinner';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {
  SegmentedControl,
  SegmentedControlItem,
} from '@astryxdesign/core/SegmentedControl';
import {TextInput} from '@astryxdesign/core/TextInput';
import {
  Table,
  pixel,
  proportional,
  useTableSortable,
  useTableSortableState,
} from '@astryxdesign/core/Table';
import type {
  TableColumn,
  TablePlugin,
  TableSortComparator,
} from '@astryxdesign/core/Table';
import {
  ArrowPathIcon as SyncIcon,
  MagnifyingGlassIcon as SearchIcon,
} from '@heroicons/react/24/outline';

import {
  fetchLatestId,
  fetchTests,
  hhmm,
  day,
  measurement,
  stamp,
  testUrl,
  worstLevel,
} from '../api';
import type {JigStatus, SyncResponse, TestRow, TestsResponse} from '../api';
import {LevelDot, ResultLabel, WarningSummary} from '../components/status';

// ============= DATA =============

type Scope = 'all' | 'fail';

const SCOPES: {value: Scope; label: string}[] = [
  {value: 'all', label: 'All tests'},
  {value: 'fail', label: 'Failed'},
];

/** Wait this long after the last keystroke before searching. */
const LATEST_POLL_MS = 10_000;
const SEARCH_DELAY_MS = 300;

// ============= ROW DETAIL =============

/**
 * The serial cell, plus a hover card on the whole row with the measurements
 * and warnings a technician checks before opening the full report. Attached
 * to the enclosing `<tr>` for the reasons the template explains: no
 * `rowComponent` on Table, and HoverCard's wrapper is invalid inside a row.
 */
function SerialCell({test}: {test: TestRow}) {
  const anchorRef = useRef<HTMLAnchorElement>(null);
  const hoverCard = useHoverCard({
    placement: 'below',
    alignment: 'start',
    label: `${test.serial_no} test details`,
    focusTrigger: 'always',
  });

  const attach = hoverCard.ref;
  const cardId = hoverCard.id;
  useEffect(() => {
    const row = anchorRef.current?.closest('tr');
    if (row == null) {
      return;
    }
    attach(row);
    row.setAttribute('aria-describedby', cardId);
    return () => {
      attach(null);
      row.removeAttribute('aria-describedby');
    };
  }, [attach, cardId]);

  return (
    <>
      <Link ref={anchorRef} href={testUrl(test.id)} weight="semibold">
        {test.serial_no}
      </Link>
      {hoverCard.renderHoverCard(
        <VStack gap={3} width={320}>
          <Heading level={3} accessibilityLevel={2}>
            {`${test.serial_no} · ${stamp(test.test_timestamp)}`}
          </Heading>
          <MetadataList label={{position: 'start'}}>
            <MetadataListItem label="Product">
              {test.product ?? '—'}
            </MetadataListItem>
            <MetadataListItem label="MAC address">
              {test.mac_address ?? '—'}
            </MetadataListItem>
            <MetadataListItem label="LQI">{measurement(test.lqi)}</MetadataListItem>
            <MetadataListItem label="Battery voltage">
              {measurement(test.battery_voltage, ' V')}
            </MetadataListItem>
            <MetadataListItem label="Return voltage">
              {measurement(test.return_voltage, ' V')}
            </MetadataListItem>
            <MetadataListItem label="Battery capacity">
              {measurement(test.battery_capacity, '%')}
            </MetadataListItem>
          </MetadataList>
          {test.warnings.length > 0 && (
            <VStack gap={2}>
              {test.warnings.map(w => (
                <HStack key={w.code + w.message} gap={2} vAlign="start">
                  <LevelDot level={w.level} />
                  <Text>{w.message}</Text>
                </HStack>
              ))}
            </VStack>
          )}
          <Link href={testUrl(test.id)} isStandalone>
            Open report and history
          </Link>
        </VStack>,
      )}
    </>
  );
}

// ============= COLUMNS =============

const columns: TableColumn<TestRow>[] = [
  {
    key: 'date',
    header: 'Date',
    width: pixel(112),
    sortable: true,
    renderCell: t => (
      <Text color="secondary" hasTabularNumbers>
        {day(t.test_timestamp)}
      </Text>
    ),
  },
  {
    key: 'time',
    header: 'Time',
    width: pixel(72),
    renderCell: t => <Text hasTabularNumbers>{hhmm(t.test_timestamp)}</Text>,
  },
  {
    key: 'serial_no',
    header: 'Serial',
    width: pixel(120),
    sortable: true,
    renderCell: t => <SerialCell test={t} />,
  },
  {
    key: 'result',
    header: 'Result',
    width: pixel(96),
    sortable: true,
    renderCell: t => <ResultLabel result={t.result} />,
  },
  {
    key: 'warnings',
    header: 'Warnings',
    width: proportional(2),
    sortable: true,
    renderCell: t => <WarningSummary warnings={t.warnings} />,
  },
  {
    key: 'firmware_version',
    header: 'Firmware',
    width: pixel(128),
    sortable: true,
    renderCell: t => (
      <Text color="secondary" hasTabularNumbers>
        {t.firmware_version ?? ''}
      </Text>
    ),
  },
  {
    key: 'jig',
    header: 'Jig',
    width: pixel(72),
    sortable: true,
    renderCell: t => <Text color="secondary">{t.jig}</Text>,
  },
];

const RESULT_ORDER = {fail: 0, pass: 1} as const;
const WARNING_ORDER = {red: 0, amber: 1} as const;

/** Sort the value, never the label: timestamps as ISO text, results and
 * warnings by severity, firmware by its numeric parts. */
const COMPARATORS: Partial<Record<string, TableSortComparator<TestRow>>> = {
  date: (a, b) => a.test_timestamp.localeCompare(b.test_timestamp),
  serial_no: (a, b) => a.serial_no.localeCompare(b.serial_no, 'en', {numeric: true}),
  result: (a, b) =>
    (a.result == null ? 2 : RESULT_ORDER[a.result]) -
    (b.result == null ? 2 : RESULT_ORDER[b.result]),
  warnings: (a, b) => {
    const la = worstLevel(a.warnings);
    const lb = worstLevel(b.warnings);
    return (la == null ? 2 : WARNING_ORDER[la]) - (lb == null ? 2 : WARNING_ORDER[lb]);
  },
  firmware_version: (a, b) =>
    (a.firmware_version ?? '').localeCompare(b.firmware_version ?? '', 'en', {
      numeric: true,
    }),
  jig: (a, b) => a.jig.localeCompare(b.jig),
};

// ============= EDGE ALIGNMENT =============

const FLUSH_START: React.CSSProperties = {paddingInlineStart: 0};
const FLUSH_END: React.CSSProperties = {paddingInlineEnd: 0};

function edgeStyle(
  index: number,
  total: number,
): React.CSSProperties | undefined {
  if (index === 0) {
    return FLUSH_START;
  }
  if (index === total - 1) {
    return FLUSH_END;
  }
  return undefined;
}

/** Zero padding on the outer cells so the table lines up with the
 * MetadataList above it (see the template's notes on sitting flush). */
function useFlushEdges(): TablePlugin<TestRow> {
  return useMemo(
    () => ({
      transformHeaderCell: (props, _column, columnIndex, cols) => {
        const style = edgeStyle(columnIndex, cols.length);
        return style == null
          ? props
          : {
              ...props,
              htmlProps: {
                ...props.htmlProps,
                style: {...props.htmlProps.style, ...style},
              },
            };
      },
      transformBodyCell: (props, _column, _item, columnIndex, cols) => {
        const style = edgeStyle(columnIndex, cols.length);
        return style == null
          ? props
          : {
              ...props,
              htmlProps: {
                ...props.htmlProps,
                style: {...props.htmlProps.style, ...style},
              },
            };
      },
    }),
    [],
  );
}

// ============= SUMMARY =============

const COUNT_COLUMN_WIDTH = 72;

function CountRow({
  label,
  value,
  emphasis,
}: {
  label: string;
  value: number;
  emphasis?: 'muted' | 'strong';
}) {
  const weight = emphasis === 'strong' ? 'semibold' : 'normal';
  return (
    <HStack gap={6} hAlign="end" vAlign="center">
      <Text
        weight={weight}
        color={emphasis === 'muted' ? 'secondary' : 'primary'}>
        {label}
      </Text>
      <VStack width={COUNT_COLUMN_WIDTH}>
        <Text justify="end" display="block" hasTabularNumbers weight={weight}>
          {String(value)}
        </Text>
      </VStack>
    </HStack>
  );
}

// ============= JIG STATUS =============

function JigStatusValue({jig}: {jig: JigStatus}) {
  if (jig.last_success == null && jig.last_error == null) {
    return (
      <HStack gap={2} vAlign="center">
        <StatusDot variant="neutral" label="Not synced" />
        <Text color="secondary">Not synced yet</Text>
      </HStack>
    );
  }
  if (jig.last_error != null) {
    const lastOk =
      jig.last_success == null ? '' : ` (last OK ${stamp(jig.last_success)})`;
    return (
      <HStack gap={2} vAlign="center">
        <StatusDot variant="error" label="Sync error" />
        <Text maxLines={2}>{`Error: ${jig.last_error}${lastOk}`}</Text>
      </HStack>
    );
  }
  return (
    <HStack gap={2} vAlign="center">
      <StatusDot variant="success" label="Synced" />
      <Text>{`Synced ${stamp(jig.last_success!)}`}</Text>
    </HStack>
  );
}

// ============= PAGE =============

/** Search, page and filter live in the URL (?q=&page=&failed=1), so going back from a test
 * returns to the same view. */
function initialView(): {q: string; page: number; scope: Scope} {
  const params = new URLSearchParams(window.location.search);
  const page = Number(params.get('page'));
  return {
    q: params.get('q') ?? '',
    page: Number.isInteger(page) && page > 1 ? page : 1,
    scope: params.get('failed') === '1' ? 'fail' : 'all',
  };
}

export default function LatestTestsPage() {
  const showToast = useToast();
  const [initial] = useState(initialView);
  const [query, setQuery] = useState(initial.q);
  const [search, setSearch] = useState(initial.q); // the query actually sent
  const [page, setPage] = useState(initial.page);
  const [scope, setScope] = useState<Scope>(initial.scope);

  useEffect(() => {
    const params = new URLSearchParams();
    if (search) {
      params.set('q', search);
    }
    if (page > 1) {
      params.set('page', String(page));
    }
    if (scope === 'fail') {
      params.set('failed', '1');
    }
    const url = params.size > 0 ? `/?${params}` : '/';
    if (url !== window.location.pathname + window.location.search) {
      window.history.replaceState(null, '', url);
    }
  }, [search, page, scope]);
  const [data, setData] = useState<TestsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  // Debounce typing into one server search; a new search starts at page 1.
  useEffect(() => {
    if (query.trim() === search) {
      return; // nothing new to search (also when the page opens with ?q= from the URL)
    }
    const timer = setTimeout(() => {
      setSearch(query.trim());
      setPage(1);
    }, SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [query, search]);

  useEffect(() => {
    let isCurrent = true;
    setIsLoading(true);
    fetchTests(search, page)
      .then(response => {
        if (isCurrent) {
          setData(response);
          setError(null);
        }
      })
      .catch((e: Error) => {
        if (isCurrent) {
          setError(e.message);
        }
      })
      .finally(() => {
        if (isCurrent) {
          setIsLoading(false);
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [search, page, reloadKey]);

  const reload = useCallback(() => setReloadKey(k => k + 1), []);

  // The background sync imports new tests on its own; check for them and refresh the
  // first page so a new test shows up without pressing Sync now or reloading.
  useEffect(() => {
    let lastId: number | null = null;
    const check = () => {
      if (document.hidden) {
        return;
      }
      fetchLatestId()
        .then(({id}) => {
          if (lastId !== null && id !== lastId && page === 1) {
            reload();
          }
          lastId = id;
        })
        .catch(() => {});
    };
    check();
    const timer = setInterval(check, LATEST_POLL_MS);
    return () => clearInterval(timer);
  }, [page, reload]);

  const syncNow = async () => {
    const res = await fetch('/api/sync', {method: 'POST'});
    if (res.status === 409) {
      showToast({body: 'A sync is already running.', uniqueID: 'sync'});
      return;
    }
    if (!res.ok) {
      showToast({body: `Sync failed: the server answered ${res.status}.`, uniqueID: 'sync'});
      return;
    }
    const result: SyncResponse = await res.json();
    const problems = Object.entries(result.errors).map(
      ([jig, message]) => `${jig}: ${message}`,
    );
    showToast({
      body:
        problems.length > 0
          ? `Sync problem: ${problems.join('; ')}`
          : `Sync finished: ${result.new_tests} new test(s).`,
      uniqueID: 'sync',
    });
    reload();
  };

  const loaded = data?.tests ?? [];

  // One narrowed array; the table and every count below read it.
  const visible = useMemo(
    () => (scope === 'all' ? loaded : loaded.filter(t => t.result === 'fail')),
    [loaded, scope],
  );

  const {sortedData, sortConfig} = useTableSortableState<TestRow>({
    data: visible,
    comparators: COMPARATORS,
  });
  const sortPlugin = useTableSortable<TestRow>(sortConfig);
  const flushPlugin = useFlushEdges();

  const counts = useMemo(
    () => ({
      pass: visible.filter(t => t.result === 'pass').length,
      fail: visible.filter(t => t.result === 'fail').length,
      warned: visible.filter(t => t.warnings.length > 0).length,
    }),
    [visible],
  );

  const clearEverything = () => {
    setQuery('');
    setSearch('');
    setPage(1);
    setScope('all');
  };

  const title = search === '' ? 'Latest tests' : `Results for “${search}”`;

  let body: React.ReactNode;
  if (data == null && error != null) {
    body = (
      <EmptyState
        title="Could not load tests"
        description={`${error} Check that the SmartWing app (app.py) is running.`}
        actions={<Button label="Try again" variant="secondary" onClick={reload} />}
      />
    );
  } else if (data == null) {
    body = (
      <HStack hAlign="center" padding={8}>
        <Spinner label="Loading tests" />
      </HStack>
    );
  } else if (loaded.length === 0) {
    body = (
      <EmptyState
        title={search === '' ? 'No tests imported yet' : 'No tests found'}
        description={
          search === ''
            ? 'Tests appear here after the first sync.'
            : `No wing serial contains “${search}”.`
        }
        actions={
          search === '' ? undefined : (
            <Button label="Clear search" variant="secondary" onClick={clearEverything} />
          )
        }
      />
    );
  } else if (visible.length === 0) {
    body = (
      <EmptyState
        title="No failed tests here"
        description="None of the tests on this page failed."
        actions={
          <Button label="Show all tests" variant="secondary" onClick={() => setScope('all')} />
        }
      />
    );
  } else {
    body = (
      <VStack gap={4}>
        <Table<TestRow>
          data={sortedData}
          columns={columns}
          idKey="id"
          density="balanced"
          dividers="none"
          hasHover
          textOverflow="truncate"
          plugins={{sort: sortPlugin, flush: flushPlugin}}
        />

        <VStack gap={3}>
          <Divider />
          <CountRow label="Passed" value={counts.pass} />
          <CountRow label="Failed" value={counts.fail} />
          <CountRow label="With warnings" value={counts.warned} emphasis="muted" />
          <Divider />
          <CountRow label="Tests shown" value={visible.length} emphasis="strong" />
          <Divider />
        </VStack>
      </VStack>
    );
  }

  return (
    <Layout
      height="fill"
      contentWidth={1120}
      content={
        <LayoutContent role="main" padding={0}>
          <VStack padding={4} gap={8}>
            <VStack gap={6} paddingBlockEnd={4}>
              <HStack gap={3} vAlign="center" wrap="wrap">
                <StackItem size="fill">
                  <Heading level={1}>{title}</Heading>
                </StackItem>
                {isLoading && data != null && <Spinner label="Refreshing" size="sm" />}
                <Button
                  label="Sync now"
                  variant="secondary"
                  icon={<Icon icon={SyncIcon} size="sm" />}
                  clickAction={syncNow}
                />
              </HStack>
              {data != null && data.jigs.length > 0 && (
                <MetadataList
                  columns="multi"
                  orientation="vertical"
                  label={{position: 'top'}}>
                  {data.jigs.map(jig => (
                    <MetadataListItem key={jig.host} label={`${jig.name} (${jig.host})`}>
                      <JigStatusValue jig={jig} />
                    </MetadataListItem>
                  ))}
                  <MetadataListItem label="Automatic sync">
                    {`Every ${data.interval_seconds} s`}
                  </MetadataListItem>
                </MetadataList>
              )}
              {error != null && data != null && (
                <Banner
                  status="error"
                  title="Could not refresh"
                  description={`${error} Showing the last tests loaded.`}
                  endContent={<Button label="Try again" variant="secondary" onClick={reload} />}
                />
              )}
            </VStack>

            <HStack gap={3} vAlign="center" hAlign="between" wrap="wrap">
              <SegmentedControl
                label="Filter by result"
                value={scope}
                onChange={value => setScope(value as Scope)}>
                {SCOPES.map(s => (
                  <SegmentedControlItem key={s.value} value={s.value} label={s.label} />
                ))}
              </SegmentedControl>
              <VStack width={300}>
                <TextInput
                  label="Search by serial"
                  isLabelHidden
                  value={query}
                  onChange={setQuery}
                  placeholder="Serial, e.g. W28378"
                  startIcon={<Icon icon={SearchIcon} size="sm" />}
                />
              </VStack>
            </HStack>

            <VStack gap={6}>
              {body}

              {visible.length > 0 && scope !== 'all' && (
                <Banner
                  status="warning"
                  title="Filtered view: failed tests on this page only"
                  description={`Showing ${visible.length} of ${loaded.length} tests loaded. Search by serial to look through the whole history.`}
                  endContent={
                    <Button
                      label="Show all tests"
                      variant="secondary"
                      onClick={() => setScope('all')}
                    />
                  }
                />
              )}

              {data != null && (page > 1 || data.has_more) && (
                <HStack gap={2}>
                  {page > 1 && (
                    <Button label="← Newer" variant="secondary" onClick={() => setPage(p => p - 1)} />
                  )}
                  {data.has_more && (
                    <Button label="Older →" variant="secondary" onClick={() => setPage(p => p + 1)} />
                  )}
                </HStack>
              )}

              <Text size="sm" color="secondary">
                <Link href="/wings">List of frequently repaired or tested wings</Link>
              </Text>
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
