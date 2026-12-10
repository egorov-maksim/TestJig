// Built from the Astryx `detail-page` template (Copyright (c) Meta Platforms, Inc. and affiliates).

/**
 * One SmartWing test: its result and warnings, the report to paste into IFS,
 * the wing's failures/replacements with a voltage chart, and the wing's other
 * tests in the side panel.
 *
 * Data comes from `/api/tests/<id>` (app.py), which uses the same report,
 * PASS/FAIL rule, warnings and failure/replacement grouping as the Flask page.
 *
 * Kept from the template: the two-column frame (summary header, main sections,
 * fixed-width side panel that moves below the content on narrow screens) and
 * its section spacing.
 */

import {useEffect, useMemo, useState} from 'react';
import type {ReactNode} from 'react';
import {useMediaQuery, useClipboard} from '@astryxdesign/core/hooks';
import {
  Layout,
  LayoutHeader,
  LayoutContent,
  LayoutPanel,
  VStack,
  HStack,
  StackItem,
  Section,
} from '@astryxdesign/core/Layout';
import {Text, Heading} from '@astryxdesign/core/Text';
import {Badge} from '@astryxdesign/core/Badge';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {CodeBlock} from '@astryxdesign/core/CodeBlock';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {List, ListItem} from '@astryxdesign/core/List';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {
  SegmentedControl,
  SegmentedControlItem,
} from '@astryxdesign/core/SegmentedControl';
import {Spinner} from '@astryxdesign/core/Spinner';
import {Table, pixel, proportional, useTableRowStatus} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {useToast} from '@astryxdesign/core/Toast';
import {rtlStyles} from '@astryxdesign/core/utils';
import {
  ArrowLeftIcon,
  CheckIcon,
  ClipboardDocumentIcon,
} from '@heroicons/react/24/outline';

import {
  NotFoundError,
  VOLTAGE_LABEL,
  day,
  days,
  fetchTest,
  stamp,
  testUrl,
  worstLevel,
} from '../api';
import type {
  Analysis,
  Episode,
  Level,
  TestDetailResponse,
  TestRow,
  TrendPoint,
} from '../api';
import {LevelDot, ResultLabel} from '../components/status';
import {CurrentChart, CURRENT_LABEL, hasCurrent} from '../components/CurrentChart';
import {VoltageChart} from '../components/VoltageChart';

function Bullet() {
  return (
    <Text type="supporting" color="secondary">
      {'・'}
    </Text>
  );
}

// ─── Back to the list ───────────────────────────────────────────────────────
/** Return to the list the user came from (same search, page and filter); else open it fresh. */
function goBackToList(e: {preventDefault: () => void}) {
  try {
    const from = new URL(document.referrer);
    if (from.origin === window.location.origin && from.pathname === '/' && window.history.length > 1) {
      e.preventDefault();
      window.history.back();
    }
  } catch {
    // no referrer: follow the link to the list
  }
}

function BackToListButton({size = 'md'}: {size?: 'md' | 'lg'}) {
  return (
    <Button
      label="Back to all tests"
      variant="secondary"
      size={size}
      href="/"
      onClick={goBackToList}
      icon={<Icon icon={ArrowLeftIcon} size="sm" color="inherit" xstyle={rtlStyles.mirror} />}
    />
  );
}

// ─── Page Header ────────────────────────────────────────────────────────────
function PageHeader({test}: {test: TestRow}) {
  const facts = [
    test.test_timestamp.replace('T', ' '),
    test.jig,
    test.product,
    test.firmware_version && `Firmware ${test.firmware_version}`,
  ].filter((f): f is string => Boolean(f));
  return (
    <LayoutHeader hasDivider padding={4}>
      <VStack gap={3}>
        <HStack>
          <BackToListButton />
        </HStack>
        <Heading level={1} maxLines={1}>
          {test.serial_no}
        </Heading>
        <HStack gap={1} vAlign="center" wrap="wrap">
          <ResultLabel result={test.result} />
          {facts.map(fact => (
            <HStack key={fact} gap={1} vAlign="center">
              <Bullet />
              <Text type="body" maxLines={1}>
                {fact}
              </Text>
            </HStack>
          ))}
        </HStack>
      </VStack>
    </LayoutHeader>
  );
}

// ─── Warnings ───────────────────────────────────────────────────────────────
function Warnings({test}: {test: TestRow}) {
  if (test.warnings.length === 0) {
    return null;
  }
  return (
    <VStack gap={2}>
      {test.warnings.map(w => (
        <Banner
          key={w.code + w.message}
          status={w.level === 'red' ? 'error' : 'warning'}
          title={w.message}
        />
      ))}
    </VStack>
  );
}

// ─── IFS report ─────────────────────────────────────────────────────────────
/** Copy with the browser copy command, for pages served over plain http. */
function legacyCopy(text: string): boolean {
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

function ReportSection({
  report,
  fields,
  isNarrow,
}: {
  report: string;
  fields: [string, string][];
  isNarrow: boolean;
}) {
  const showToast = useToast();
  const {copy, isCopied} = useClipboard({announce: 'Report copied'});
  // The app is usually opened by IP over plain http, where the Clipboard API
  // does not exist; then the legacy copy command does the job (as app.js did).
  const [isLegacyCopied, setIsLegacyCopied] = useState(false);
  useEffect(() => {
    if (!isLegacyCopied) {
      return;
    }
    const timer = setTimeout(() => setIsLegacyCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [isLegacyCopied]);
  const onCopy = async () => {
    if (await copy(report)) {
      return;
    }
    if (legacyCopy(report)) {
      setIsLegacyCopied(true);
      return;
    }
    showToast({
      body: 'Copy failed. Select the report text and copy it manually.',
      uniqueID: 'copy-failed',
    });
  };
  const copied = isCopied || isLegacyCopied;
  return (
    <Section>
      <VStack gap={4}>
        <HStack vAlign="center" gap={2} wrap="wrap">
          <StackItem size="fill">
            <Heading level={2}>Report for IFS</Heading>
          </StackItem>
          <Button
            label={copied ? 'Copied' : 'Copy for IFS'}
            variant="ifs"
            size="lg"
            icon={<Icon icon={copied ? CheckIcon : ClipboardDocumentIcon} size="sm" />}
            onClick={onCopy}
          />
        </HStack>
        {/* Wide screens show the exact text that is copied; on a phone the
            padded columns do not fit, so the same lines read as a list. */}
        {isNarrow ? (
          <MetadataList label={{position: 'start'}}>
            {fields.map(([name, value], i) => (
              <MetadataListItem key={`${i}-${name}`} label={name}>
                {value === '' ? '—' : value}
              </MetadataListItem>
            ))}
          </MetadataList>
        ) : (
          <CodeBlock code={report} language="plaintext" hasCopyButton={false} width="100%" isWrapped />
        )}
      </VStack>
    </Section>
  );
}

// ─── Failures/replacements ──────────────────────────────────────────────────
function summary(analysis: Analysis, testCount: number): string {
  if (analysis.count === 1) {
    return `1 failure/replacement (${testCount} tests)`;
  }
  let text = `${analysis.count} failures/replacements`;
  if (analysis.span_days != null) {
    text += analysis.span_days === 0 ? ' on the same day' : ` in ${days(analysis.span_days)}`;
  }
  if (analysis.avg_interval_days) {
    text += `, every ~${days(analysis.avg_interval_days)} on average`;
  }
  return text;
}

const sincePrevious = (ep: Episode) => {
  if (ep.number === 1) {
    return 'first seen';
  }
  if (ep.gap_days == null) {
    return '–';
  }
  return ep.gap_days === 0 ? 'same day' : days(ep.gap_days);
};

const episodeColumns: TableColumn<Episode>[] = [
  {
    key: 'number',
    header: '#',
    width: pixel(56),
    renderCell: ep => <Link href={testUrl(ep.last_id)}>{`#${ep.number}`}</Link>,
  },
  {
    key: 'start',
    header: 'Date',
    width: proportional(1),
    renderCell: ep => (
      <Text hasTabularNumbers>
        {day(ep.start) + (day(ep.end) !== day(ep.start) ? ` – ${day(ep.end)}` : '')}
      </Text>
    ),
  },
  {
    key: 'test_count',
    header: 'Tests',
    width: pixel(64),
    align: 'end',
    renderCell: ep => <Text hasTabularNumbers>{String(ep.test_count)}</Text>,
  },
  {
    key: 'last_result',
    header: 'Last result',
    width: pixel(112),
    renderCell: ep => <ResultLabel result={ep.last_result} />,
  },
  {
    key: 'gap_days',
    header: 'Since previous',
    width: pixel(120),
    renderCell: ep => <Text color="secondary">{sincePrevious(ep)}</Text>,
  },
  {
    key: 'issues',
    header: 'Voltage issues',
    width: proportional(1.25),
    renderCell: ep => <Text>{ep.issues.map(code => VOLTAGE_LABEL[code]).join(', ')}</Text>,
  },
];

function voltageText(value: number | null, level: 'red' | 'amber' | null) {
  if (value == null) {
    return <Text color="secondary">—</Text>;
  }
  return (
    <HStack gap={2} vAlign="center">
      <Text hasTabularNumbers>{`${value} V`}</Text>
      {level && (
        <>
          <LevelDot level={level} />
          <Text color="secondary">{level === 'red' ? 'Below red limit' : 'Below amber limit'}</Text>
        </>
      )}
    </HStack>
  );
}

function currentText(value: number | null, level: Level | null, words: Record<Level, string>) {
  if (value == null) {
    return <Text color="secondary">—</Text>;
  }
  return (
    <HStack gap={2} vAlign="center">
      <Text hasTabularNumbers>{`${value} mA`}</Text>
      {level && (
        <>
          <LevelDot level={level} />
          <Text color="secondary">{words[level]}</Text>
        </>
      )}
    </HStack>
  );
}

const pointColumns: TableColumn<TrendPoint>[] = [
  {
    key: 'episode',
    header: '#',
    width: pixel(56),
    renderCell: p => <Text color="secondary">{`#${p.episode}`}</Text>,
  },
  {
    key: 'test_timestamp',
    header: 'Test',
    width: pixel(160),
    renderCell: p => <Link href={testUrl(p.id)}>{stamp(p.test_timestamp)}</Link>,
  },
  {
    key: 'battery_voltage',
    header: 'Battery voltage',
    width: proportional(1),
    renderCell: p => voltageText(p.battery_voltage, p.battery_level),
  },
  {
    key: 'return_voltage',
    header: 'Return voltage',
    width: proportional(1),
    renderCell: p => voltageText(p.return_voltage, p.return_level),
  },
];

const currentColumns: TableColumn<TrendPoint>[] = [
  ...pointColumns.slice(0, 2),
  {
    key: 'current_draw',
    header: `${CURRENT_LABEL.current_draw} (size)`,
    width: proportional(1),
    renderCell: p =>
      currentText(p.current_draw, p.current_draw_level, {
        red: 'Above red limit',
        amber: 'Above amber limit',
      }),
  },
  {
    key: 'charge_current',
    header: CURRENT_LABEL.charge_current,
    width: proportional(1),
    renderCell: p =>
      currentText(p.charge_current, p.charge_current_level, {
        red: 'Below red limit',
        amber: 'Below amber limit',
      }),
  },
];

/** A heading, a Chart/Table switch, and the chosen view. */
function TrendBlock({
  title,
  controlLabel,
  chart,
  table,
}: {
  title: string;
  controlLabel: string;
  chart: ReactNode;
  table: ReactNode;
}) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  return (
    <VStack gap={4}>
      <HStack vAlign="center" gap={2} wrap="wrap">
        <StackItem size="fill">
          <Heading level={3}>{title}</Heading>
        </StackItem>
        <SegmentedControl
          label={controlLabel}
          size="sm"
          value={view}
          onChange={value => setView(value as 'chart' | 'table')}>
          <SegmentedControlItem value="chart" label="Chart" />
          <SegmentedControlItem value="table" label="Table" />
        </SegmentedControl>
      </HStack>
      {view === 'chart' ? chart : table}
    </VStack>
  );
}

function FailuresSection({
  analysis,
  testCount,
  currentId,
}: {
  analysis: Analysis;
  testCount: number;
  currentId: number;
}) {
  const newestFirst = useMemo(() => [...analysis.episodes].reverse(), [analysis]);
  const currentEpisode = useTableRowStatus<Episode>({
    getStatus: ep =>
      ep.includes_current ? {color: 'accent', label: 'Includes this test'} : null,
  });
  const currentPoint = useTableRowStatus<TrendPoint>({
    getStatus: p => (p.id === currentId ? {color: 'accent', label: 'This test'} : null),
  });

  return (
    <Section>
      <Collapsible
        defaultIsOpen
        trigger={
          <VStack gap={0}>
            <Heading level={2}>Failures/replacements, voltage and current history</Heading>
            <Text color="secondary">{summary(analysis, testCount)}</Text>
          </VStack>
        }>
        <VStack gap={6} paddingBlockStart={4}>
          <Table<Episode>
            data={newestFirst}
            columns={episodeColumns}
            idKey="number"
            density="compact"
            plugins={{current: currentEpisode}}
          />
          <TrendBlock
            title="Battery and return voltage"
            controlLabel="Show voltages as"
            chart={<VoltageChart analysis={analysis} currentId={currentId} />}
            table={
              <Table<TrendPoint>
                data={analysis.points}
                columns={pointColumns}
                idKey="id"
                density="compact"
                plugins={{current: currentPoint}}
              />
            }
          />
          {hasCurrent(analysis) && (
            <TrendBlock
              title="Current draw and charge current"
              controlLabel="Show currents as"
              chart={<CurrentChart analysis={analysis} currentId={currentId} />}
              table={
                <Table<TrendPoint>
                  data={analysis.points}
                  columns={currentColumns}
                  idKey="id"
                  density="compact"
                  plugins={{current: currentPoint}}
                />
              }
            />
          )}
        </VStack>
      </Collapsible>
    </Section>
  );
}

// ─── History panel ──────────────────────────────────────────────────────────
function HistoryList({
  history,
  currentId,
  serial,
  headingLevel = 2,
}: {
  history: TestRow[];
  currentId: number;
  serial: string;
  headingLevel?: 2 | 3;
}) {
  return (
    <VStack gap={2}>
      <HStack gap={2} vAlign="center">
        <Heading level={4} accessibilityLevel={headingLevel}>
          {`History for ${serial}`}
        </Heading>
        <Text color="secondary">{`(${history.length})`}</Text>
      </HStack>
      <List edge="outset" density="compact">
        {history.map(h => {
          const level = worstLevel(h.warnings);
          return (
            <ListItem
              key={h.id}
              itemKey={h.id}
              href={testUrl(h.id)}
              isSelected={h.id === currentId}
              label={stamp(h.test_timestamp)}
              description={h.jig}
              endContent={
                <HStack gap={2} vAlign="center">
                  <ResultLabel result={h.result} />
                  {level && (
                    <Badge
                      variant={level === 'red' ? 'error' : 'warning'}
                      label={h.warnings.length === 1 ? '1 warning' : `${h.warnings.length} warnings`}
                    />
                  )}
                </HStack>
              }
            />
          );
        })}
      </List>
    </VStack>
  );
}

// ─── Main Page ──────────────────────────────────────────────────────────────
type Load =
  | {state: 'loading'}
  | {state: 'error'; message: string}
  | {state: 'not-found'}
  | {state: 'ready'; data: TestDetailResponse};

export default function TestDetailPage({testId}: {testId: number}) {
  const isNarrow = useMediaQuery('(max-width: 1024px)', true);
  const [load, setLoad] = useState<Load>({state: 'loading'});
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let isCurrent = true;
    setLoad({state: 'loading'});
    fetchTest(testId)
      .then(data => isCurrent && setLoad({state: 'ready', data}))
      .catch((e: Error) => {
        if (isCurrent) {
          setLoad(
            e instanceof NotFoundError
              ? {state: 'not-found'}
              : {state: 'error', message: e.message},
          );
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [testId, reloadKey]);

  useEffect(() => {
    if (load.state === 'ready') {
      document.title = `${load.data.test.serial_no} – SmartWing Tests`;
    }
  }, [load]);

  if (load.state !== 'ready') {
    let body;
    if (load.state === 'loading') {
      body = <Spinner label="Loading test" />;
    } else if (load.state === 'not-found') {
      body = (
        <EmptyState
          title="Test not found"
          description="There is no test with this number. It may have been mistyped."
          actions={<Button label="Latest tests" variant="secondary" onClick={() => (window.location.href = '/')} />}
        />
      );
    } else {
      body = (
        <EmptyState
          title="Could not load this test"
          description={`${load.message} Check that the SmartWing app (app.py) is running.`}
          actions={<Button label="Try again" variant="secondary" onClick={() => setReloadKey(k => k + 1)} />}
        />
      );
    }
    return (
      <Layout
        height="fill"
        contentWidth={1000}
        content={
          <LayoutContent role="main">
            <HStack hAlign="center" padding={8}>
              {body}
            </HStack>
          </LayoutContent>
        }
      />
    );
  }

  const {test, history, analysis, ifs_report, fields} = load.data;
  const historyList = (level: 2 | 3) => (
    <HistoryList history={history} currentId={test.id} serial={test.serial_no} headingLevel={level} />
  );

  return (
    <Layout
      height="fill"
      contentWidth={1000}
      defaultHasDividers
      header={<PageHeader test={test} />}
      content={
        <LayoutContent role="main">
          <VStack gap={4}>
            <Warnings test={test} />
            <ReportSection report={ifs_report} fields={fields} isNarrow={isNarrow} />
            {analysis && (
              <FailuresSection analysis={analysis} testCount={history.length} currentId={test.id} />
            )}
            {/* Narrow screens: the history follows the main column. */}
            {isNarrow && <Section>{historyList(2)}</Section>}
            {/* The report is long: a second way back at the end, where the reader stops. */}
            <HStack paddingBlock={4}>
              <BackToListButton size="lg" />
            </HStack>
          </VStack>
        </LayoutContent>
      }
      end={
        !isNarrow ? (
          <LayoutPanel width={320} padding={4} role="complementary">
            {historyList(2)}
          </LayoutPanel>
        ) : undefined
      }
    />
  );
}
