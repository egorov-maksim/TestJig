import {HStack} from '@astryxdesign/core/Layout';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Text} from '@astryxdesign/core/Text';

import {RESULT_LABEL, worstLevel} from '../api';
import type {Level, Result, TestWarning} from '../api';

/** PASS/FAIL as a dot plus its word (color is never the only signal). */
export function ResultLabel({result}: {result: Result}) {
  if (result == null) {
    return <Text color="secondary">—</Text>;
  }
  return (
    <HStack gap={2} vAlign="center">
      <StatusDot
        variant={result === 'pass' ? 'success' : 'error'}
        label={RESULT_LABEL[result]}
      />
      <Text weight="medium">{RESULT_LABEL[result]}</Text>
    </HStack>
  );
}

export function LevelDot({level}: {level: Level}) {
  return (
    <StatusDot
      variant={level === 'red' ? 'error' : 'warning'}
      label={level === 'red' ? 'Serious warning' : 'Warning'}
    />
  );
}

/** The most serious warning, one line, with a count of the rest. */
export function WarningSummary({warnings}: {warnings: TestWarning[]}) {
  const level = worstLevel(warnings);
  if (level == null) {
    return null;
  }
  const more = warnings.length > 1 ? ` (+${warnings.length - 1})` : '';
  return (
    <HStack gap={2} vAlign="center">
      <LevelDot level={level} />
      <Text maxLines={1} color="secondary">
        {warnings[0].message + more}
      </Text>
    </HStack>
  );
}
