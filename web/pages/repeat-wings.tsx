// Built from the Astryx `table-page` template (Copyright (c) Meta Platforms, Inc. and affiliates).

/**
 * Frequently repaired or tested wings: wings ranked by how many failures/replacements they have had.
 *
 * The data comes from the Flask app's `/api/wings` (app.py), which ranks the
 * same way as the server-rendered /wings page: most failures/replacements
 * first, then the most recent. Tests of one wing within `gap_hours` of each
 * other count as one failure/replacement. Serials link to the wing's last test.
 *
 * `min` and `page` live in the address (`/wings?min=3&page=2`) so a view can be
 * bookmarked or shared, as with the Flask page.
 *
 * Kept from the template: one `visible` array feeds the table and the count
 * under it; outer cells sit flush via `useFlushEdges`.
 */

import {useCallback, useEffect, useMemo, useState} from 'react';

import {HStack, Layout, LayoutContent, StackItem, VStack} from '@astryxdesign/core/Layout';
import {Heading, Text} from '@astryxdesign/core/Text';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {Divider} from '@astryxdesign/core/Divider';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Link} from '@astryxdesign/core/Link';
import {NumberInput} from '@astryxdesign/core/NumberInput';
import {Spinner} from '@astryxdesign/core/Spinner';
import {useMediaQuery} from '@astryxdesign/core/hooks';
import {
  Table,
  pixel,
  proportional,
  useTableSortable,
  useTableSortableState,
} from '@astryxdesign/core/Table';
import type {TableColumn, TablePlugin, TableSortComparator} from '@astryxdesign/core/Table';

import {day, days, fetchWings, testUrl} from '../api';
import type {WingRow, WingsResponse} from '../api';
import {ResultLabel} from '../components/status';

// ============= ADDRESS =============

const DEFAULT_MIN = 2;

/** Same rules as the Flask page: not a number → 2, below 1 → 1. */
function readAddress(): {min: number; page: number} {
  const params = new URLSearchParams(window.location.search);
  const min = Number.parseInt(params.get('min') ?? '', 10);
  const page = Number.parseInt(params.get('page') ?? '', 10);
  return {
    min: Number.isNaN(min) ? DEFAULT_MIN : Math.max(min, 1),
    page: Number.isNaN(page) ? 1 : Math.max(page, 1),
  };
}

function writeAddress(min: number, page: number) {
  const params = new URLSearchParams();
  if (min !== DEFAULT_MIN) {
    params.set('min', String(min));
  }
  if (page > 1) {
    params.set('page', String(page));
  }
  const query = params.toString();
  window.history.replaceState(null, '', query === '' ? '/wings' : `/wings?${query}`);
}

// ============= COLUMNS =============

function interval(n: number | null): string {
  if (n == null) {
    return '–';
  }
  return n === 0 ? 'same day' : `~${days(n)}`;
}

const columns: TableColumn<WingRow>[] = [
  {
    key: 'serial_no',
    header: 'Serial',
    width: proportional(1),
    sortable: true,
    renderCell: w => (
      <Link href={testUrl(w.last_id)} weight="semibold">
        {w.serial_no}
      </Link>
    ),
  },
  {
    key: 'count',
    header: 'Failures/replacements',
    width: pixel(184),
    sortable: true,
    renderCell: w => <Text hasTabularNumbers>{String(w.count)}</Text>,
  },
  {
    key: 'first',
    header: 'First seen',
    width: pixel(120),
    sortable: true,
    renderCell: w => (
      <Text color="secondary" hasTabularNumbers>
        {day(w.first)}
      </Text>
    ),
  },
  {
    key: 'last',
    header: 'Last seen',
    width: pixel(120),
    sortable: true,
    renderCell: w => (
      <Text color="secondary" hasTabularNumbers>
        {day(w.last)}
      </Text>
    ),
  },
  {
    key: 'avg_interval_days',
    header: 'Average interval',
    width: pixel(152),
    sortable: true,
    renderCell: w => (
      <Text color="secondary" hasTabularNumbers>
        {interval(w.avg_interval_days)}
      </Text>
    ),
  },
  {
    key: 'last_result',
    header: 'Last result',
    width: pixel(112),
    sortable: true,
    renderCell: w => <ResultLabel result={w.last_result} />,
  },
];

const NARROW_HIDDEN = new Set(['first', 'last', 'avg_interval_days']);

const RESULT_ORDER = {fail: 0, pass: 1} as const;

/** Sort the value, never the label. No interval sorts after every interval. */
const COMPARATORS: Partial<Record<string, TableSortComparator<WingRow>>> = {
  serial_no: (a, b) => a.serial_no.localeCompare(b.serial_no, 'en', {numeric: true}),
  count: (a, b) => a.count - b.count,
  first: (a, b) => a.first.localeCompare(b.first),
  last: (a, b) => a.last.localeCompare(b.last),
  avg_interval_days: (a, b) =>
    (a.avg_interval_days ?? Infinity) - (b.avg_interval_days ?? Infinity),
  last_result: (a, b) =>
    (a.last_result == null ? 2 : RESULT_ORDER[a.last_result]) -
    (b.last_result == null ? 2 : RESULT_ORDER[b.last_result]),
};

// ============= EDGE ALIGNMENT =============

const FLUSH_START: React.CSSProperties = {paddingInlineStart: 0};
const FLUSH_END: React.CSSProperties = {paddingInlineEnd: 0};

function edgeStyle(index: number, total: number): React.CSSProperties | undefined {
  if (index === 0) {
    return FLUSH_START;
  }
  if (index === total - 1) {
    return FLUSH_END;
  }
  return undefined;
}

/** Zero padding on the outer cells so the table lines up with the text above it. */
function useFlushEdges(): TablePlugin<WingRow> {
  return useMemo(
    () => ({
      transformHeaderCell: (props, _column, columnIndex, cols) => {
        const style = edgeStyle(columnIndex, cols.length);
        return style == null
          ? props
          : {...props, htmlProps: {...props.htmlProps, style: {...props.htmlProps.style, ...style}}};
      },
      transformBodyCell: (props, _column, _item, columnIndex, cols) => {
        const style = edgeStyle(columnIndex, cols.length);
        return style == null
          ? props
          : {...props, htmlProps: {...props.htmlProps, style: {...props.htmlProps.style, ...style}}};
      },
    }),
    [],
  );
}

// ============= PAGE =============

export default function RepeatWingsPage() {
  const initial = useMemo(readAddress, []);
  const [min, setMin] = useState(initial.min);
  const [page, setPage] = useState(initial.page);
  const [data, setData] = useState<WingsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    document.title = 'Frequently repaired or tested wings – SmartWing Tests';
  }, []);

  useEffect(() => {
    writeAddress(min, page);
    let isCurrent = true;
    setIsLoading(true);
    fetchWings(min, page)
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
  }, [min, page, reloadKey]);

  const reload = useCallback(() => setReloadKey(k => k + 1), []);

  const changeMin = (value: number) => {
    setMin(Math.max(Math.round(value), 1));
    setPage(1);
  };

  const visible = data?.wings ?? [];
  const {sortedData, sortConfig} = useTableSortableState<WingRow>({
    data: visible,
    comparators: COMPARATORS,
  });
  const sortPlugin = useTableSortable<WingRow>(sortConfig);
  const flushPlugin = useFlushEdges();
  // A phone keeps serial, count and last result; dates are on the wing's page.
  const isNarrow = useMediaQuery('(max-width: 640px)');
  const shownColumns = useMemo(
    () =>
      isNarrow
        ? columns
            .filter(c => !NARROW_HIDDEN.has(c.key))
            .map(c => (c.key === 'count' ? {...c, header: 'Failures', width: pixel(104)} : c))
        : columns,
    [isNarrow],
  );

  let body: React.ReactNode;
  if (data == null && error != null) {
    body = (
      <EmptyState
        title="Could not load the list of wings"
        description={`${error} Check that the SmartWing app (app.py) is running.`}
        actions={<Button label="Try again" variant="secondary" onClick={reload} />}
      />
    );
  } else if (data == null) {
    body = (
      <HStack hAlign="center" padding={8}>
        <Spinner label="Loading wings" />
      </HStack>
    );
  } else if (visible.length === 0) {
    body = (
      <EmptyState
        title="No frequently repaired or tested wings"
        description={`No wings with ${data.min} or more failures/replacements.`}
        actions={
          data.min > DEFAULT_MIN ? (
            <Button
              label={`Show wings with ${DEFAULT_MIN} or more`}
              variant="secondary"
              onClick={() => changeMin(DEFAULT_MIN)}
            />
          ) : undefined
        }
      />
    );
  } else {
    body = (
      <VStack gap={4}>
        <Table<WingRow>
          data={sortedData}
          columns={shownColumns}
          idKey="serial_no"
          density="balanced"
          dividers="none"
          hasHover
          textOverflow="truncate"
          plugins={{sort: sortPlugin, flush: flushPlugin}}
        />
        <VStack gap={3}>
          <Divider />
          <HStack gap={6} hAlign="end" vAlign="center">
            <Text weight="semibold">Wings shown</Text>
            <VStack width={72}>
              <Text justify="end" display="block" hasTabularNumbers weight="semibold">
                {String(visible.length)}
              </Text>
            </VStack>
          </HStack>
          <Divider />
        </VStack>
      </VStack>
    );
  }

  const shownMin = data?.min ?? min;

  return (
    <Layout
      height="fill"
      contentWidth={1120}
      content={
        <LayoutContent role="main" padding={0}>
          <VStack padding={4} gap={8}>
            <VStack gap={2}>
              <HStack gap={3} vAlign="center">
                <StackItem size="fill">
                  <Heading level={1}>Frequently repaired or tested wings</Heading>
                </StackItem>
                {isLoading && data != null && <Spinner label="Refreshing" size="sm" />}
              </HStack>
              <Text color="secondary">
                {`Wings with ${shownMin} or more failures/replacements, most first.` +
                  (data == null
                    ? ''
                    : ` Tests of the same wing within ${data.gap_hours} hours of each other count as one.`)}
              </Text>
              <VStack paddingBlockStart={4}>
                <NumberInput
                  label="Minimum failures/replacements"
                  value={min}
                  onChange={changeMin}
                  min={1}
                  step={1}
                  width={240}
                />
              </VStack>
              {error != null && data != null && (
                <Banner
                  status="error"
                  title="Could not refresh"
                  description={`${error} Showing the last wings loaded.`}
                  endContent={<Button label="Try again" variant="secondary" onClick={reload} />}
                />
              )}
            </VStack>

            <VStack gap={6}>
              {body}

              {data != null && (page > 1 || data.has_more) && (
                <HStack gap={2}>
                  {page > 1 && (
                    <Button
                      label="← Previous"
                      variant="secondary"
                      onClick={() => setPage(p => p - 1)}
                    />
                  )}
                  {data.has_more && (
                    <Button label="Next →" variant="secondary" onClick={() => setPage(p => p + 1)} />
                  )}
                </HStack>
              )}
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
