// Built from the Astryx `settings` template (Copyright (c) Meta Platforms, Inc. and affiliates).

/**
 * Settings: the warning limits, failure grouping, PASS rule and jigs, as a form.
 *
 * Data comes from the Flask app's `/api/settings` (app.py) and is saved back there. The
 * server checks every value and saves nothing when one is wrong, keeps the old config.json
 * as config.json.bak, and keeps a jig's saved password unless a new one is typed.
 * Limits, grouping and PASS apply at once; jigs and the sync interval after a restart.
 * Host, port, database and file locations stay in config.json.
 *
 * Kept from the template: one scrolling page, each section a heading and description on
 * the left with its fields beside it, sections separated by dividers. Added: a save bar
 * in the layout footer that shows whether there are unsaved changes.
 */

import {useCallback, useEffect, useMemo, useState} from 'react';

import {
  HStack,
  Layout,
  LayoutContent,
  LayoutFooter,
  LayoutHeader,
  StackItem,
  VStack,
} from '@astryxdesign/core/Layout';
import {Grid, GridSpan} from '@astryxdesign/core/Grid';
import {Heading, Text} from '@astryxdesign/core/Text';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {CheckboxList, CheckboxListItem} from '@astryxdesign/core/CheckboxList';
import {Dialog, DialogHeader} from '@astryxdesign/core/Dialog';
import {Divider} from '@astryxdesign/core/Divider';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {NumberInput} from '@astryxdesign/core/NumberInput';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Spinner} from '@astryxdesign/core/Spinner';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Switch} from '@astryxdesign/core/Switch';
import {TextInput} from '@astryxdesign/core/TextInput';
import {useMediaQuery} from '@astryxdesign/core/hooks';

import {PASSWORD_MASK, WrongPasswordError, fetchSettings, saveSettings} from '../api';
import type {FormSettings, JigSettings, SettingsResponse, VoltageLimits, WarningRules} from '../api';

// ============= FIELDS =============

/** A number that can be switched off (saved as null). Remembers the number while off. */
function OptionalNumber({
  label,
  value,
  onChange,
  fallback,
  units,
  step = 0.1,
  min,
  isReadOnly,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  fallback: number;
  units?: string;
  step?: number;
  min?: number;
  isReadOnly: boolean;
}) {
  const [remembered, setRemembered] = useState(value ?? fallback);
  const isOn = value != null;
  return (
    <HStack gap={3} vAlign="end">
      <NumberInput
        label={label}
        value={value ?? remembered}
        onChange={v => {
          setRemembered(v);
          onChange(v);
        }}
        units={units}
        step={step}
        min={min}
        width={180}
        isDisabled={!isOn}
        isReadOnly={isReadOnly}
      />
      <VStack paddingBlockEnd={2}>
        <Switch
          label="On"
          value={isOn}
          isDisabled={isReadOnly}
          onChange={checked => onChange(checked ? remembered : null)}
        />
      </VStack>
    </HStack>
  );
}

function LevelHeading({level, label}: {level: 'red' | 'amber'; label: string}) {
  return (
    <HStack gap={2} vAlign="center">
      <StatusDot variant={level === 'red' ? 'error' : 'warning'} label={label} />
      <Text weight="semibold">{label}</Text>
    </HStack>
  );
}

/** One rule with a red and an amber limit, each with its own on/off switch. */
function LevelFields<K extends string>({
  title,
  description,
  limits,
  red,
  amber,
  units,
  step = 0.1,
  onChange,
  isReadOnly,
}: {
  title: string;
  description?: string;
  limits: Record<K, number | null>;
  red: {key: K; label: string; fallback: number};
  amber: {key: K; label: string; fallback: number};
  units: string;
  step?: number;
  onChange: (limits: Record<K, number | null>) => void;
  isReadOnly: boolean;
}) {
  return (
    <VStack gap={3}>
      <VStack gap={1}>
        <Text weight="semibold">{title}</Text>
        {description != null && (
          <Text type="supporting" color="secondary">
            {description}
          </Text>
        )}
      </VStack>
      <HStack gap={8} wrap="wrap">
        {[red, amber].map(level => (
          <OptionalNumber
            key={level.key}
            label={level.label}
            value={limits[level.key]}
            onChange={v => onChange({...limits, [level.key]: v})}
            fallback={level.fallback}
            units={units}
            step={step}
            isReadOnly={isReadOnly}
          />
        ))}
      </HStack>
    </VStack>
  );
}

function VoltageFields({
  title,
  limits,
  onChange,
  isReadOnly,
  amberFallback = 15,
}: {
  title: string;
  limits: VoltageLimits;
  onChange: (limits: VoltageLimits) => void;
  isReadOnly: boolean;
  amberFallback?: number;
}) {
  return (
    <LevelFields
      title={title}
      limits={limits}
      red={{key: 'red_at_or_below', label: 'Red at or below', fallback: 13.5}}
      amber={{key: 'amber_below', label: 'Amber below', fallback: amberFallback}}
      units="V"
      onChange={v => onChange(v as VoltageLimits)}
      isReadOnly={isReadOnly}
    />
  );
}

const APPROVALS: [string, string][] = [
  ['communication_approved', 'Communication'],
  ['calibration_approved', 'Calibration'],
  ['power_approved', 'Power'],
  ['environmental_approved', 'Environmental'],
];

type RepeatChoice = 'off' | 'any' | 'red';

const toRepeatChoice = (v: WarningRules['repeat_issue']): RepeatChoice =>
  v === 'red' ? 'red' : v ? 'any' : 'off';
const fromRepeatChoice = (c: RepeatChoice): WarningRules['repeat_issue'] =>
  c === 'red' ? 'red' : c === 'any';

/** Name, address and login of one jig. A saved password shows as empty with a hint. */
function JigFields({
  jig,
  index,
  onChange,
  onRemove,
  isReadOnly,
}: {
  jig: JigSettings;
  index: number;
  onChange: (jig: JigSettings) => void;
  onRemove: () => void;
  isReadOnly: boolean;
}) {
  const hasSaved = jig.password === PASSWORD_MASK;
  return (
    <VStack gap={3}>
      <HStack gap={2} vAlign="center">
        <StackItem size="fill">
          <Text weight="semibold">{jig.name || `Jig ${index + 1}`}</Text>
        </StackItem>
        {!isReadOnly && <Button label="Remove" variant="secondary" size="sm" onClick={onRemove} />}
      </HStack>
      <Grid columns={{minWidth: 200, max: 2}} gap={4}>
        <TextInput label="Name" value={jig.name ?? ''} onChange={v => onChange({...jig, name: v})} isReadOnly={isReadOnly} />
        <TextInput
          label="IP address"
          value={jig.host ?? ''}
          onChange={v => onChange({...jig, host: v})}
          placeholder="10.31.146.130"
          isReadOnly={isReadOnly}
        />
        <TextInput
          label="Username"
          value={jig.username ?? ''}
          onChange={v => onChange({...jig, username: v})}
          isReadOnly={isReadOnly}
        />
        <TextInput
          label="Password"
          type="password"
          value={hasSaved ? '' : (jig.password ?? '')}
          placeholder={hasSaved ? 'Saved (type to change)' : ''}
          onChange={v => onChange({...jig, password: v === '' && jig.password === PASSWORD_MASK ? PASSWORD_MASK : v})}
          isReadOnly={isReadOnly}
        />
      </Grid>
    </VStack>
  );
}

// ============= SECTION =============

/** A template section: heading and description on the left, the fields beside it. */
function SettingsSection({
  title,
  description,
  isNarrow,
  children,
}: {
  title: string;
  description: string;
  isNarrow: boolean;
  children: React.ReactNode;
}) {
  return (
    <Grid columns={{minWidth: 320, max: 3}} gap={10}>
      <VStack gap={1}>
        <Heading level={3} accessibilityLevel={2}>
          {title}
        </Heading>
        <Text type="supporting" color="secondary">
          {description}
        </Text>
      </VStack>
      {isNarrow ? children : <GridSpan columns={2}>{children}</GridSpan>}
    </Grid>
  );
}

// ============= PAGE =============

export default function SettingsPage() {
  const isNarrow = useMediaQuery('(max-width: 768px)');
  const [loaded, setLoaded] = useState<SettingsResponse | null>(null);
  const [form, setForm] = useState<FormSettings | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [restartNeeded, setRestartNeeded] = useState<string[]>([]);
  const [isSaving, setIsSaving] = useState(false);
  // Shown in the save bar (a toast would cover the Save button).
  const [savedNote, setSavedNote] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    document.title = 'Settings – SmartWing Tests';
  }, []);

  useEffect(() => {
    let isCurrent = true;
    fetchSettings()
      .then(response => {
        if (isCurrent) {
          setLoaded(response);
          setForm(response.settings);
          setLoadError(null);
        }
      })
      .catch((e: Error) => {
        if (isCurrent) {
          setLoadError(e.message);
        }
      });
    return () => {
      isCurrent = false;
    };
  }, [reloadKey]);

  const reload = useCallback(() => setReloadKey(k => k + 1), []);

  const isChanged = useMemo(
    () => loaded != null && form != null && JSON.stringify(form) !== JSON.stringify(loaded.settings),
    [loaded, form],
  );

  // Ask before leaving with unsaved changes.
  useEffect(() => {
    if (!isChanged) {
      return;
    }
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [isChanged]);

  const update = (change: Partial<FormSettings>) => {
    setForm(f => (f == null ? f : {...f, ...change}));
    setSaveError(null);
    setSavedNote(null);
  };
  const updateRules = (change: Partial<WarningRules>) => {
    setForm(f => (f == null ? f : {...f, warnings: {...f.warnings, ...change}}));
    setSaveError(null);
    setSavedNote(null);
  };

  // Saving asks for the settings password each time (there is no login).
  const [isAskingPassword, setIsAskingPassword] = useState(false);
  const [password, setPassword] = useState('');
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const askPassword = () => {
    setPassword('');
    setPasswordError(null);
    setIsAskingPassword(true);
  };

  const save = async () => {
    if (form == null) {
      return;
    }
    if (password === '') {
      setPasswordError('Type the settings password.');
      return;
    }
    setIsSaving(true);
    try {
      const saved = await saveSettings(form, password);
      setIsAskingPassword(false);
      setLoaded(saved);
      setForm(saved.settings);
      setSaveError(null);
      setRestartNeeded(saved.restart_needed);
      setSavedNote(
        saved.restart_needed.length > 0
          ? 'Saved. Restart the app to apply the jig and sync changes.'
          : 'Saved. Warnings, PASS/FAIL and failure grouping use the new settings now.',
      );
    } catch (e) {
      if (e instanceof WrongPasswordError) {
        setPasswordError('Wrong password. Try again.');
        setPassword('');
      } else {
        setIsAskingPassword(false);
        setSaveError((e as Error).message);
      }
    } finally {
      setIsSaving(false);
    }
  };

  if (form == null || loaded == null) {
    return (
      <Layout
        height="fill"
        contentWidth={1120}
        content={
          <LayoutContent role="main" padding={4}>
            {loadError != null ? (
              <EmptyState
                title="Could not load settings"
                description={`${loadError} Check that the SmartWing app (app.py) is running.`}
                actions={<Button label="Try again" variant="secondary" onClick={reload} />}
              />
            ) : (
              <HStack hAlign="center" padding={8}>
                <Spinner label="Loading settings" />
              </HStack>
            )}
          </LayoutContent>
        }
      />
    );
  }

  const isReadOnly = !loaded.editable;
  const rules = form.warnings;
  const ff = rules.frequent_failures;

  return (
    <Layout
      height="fill"
      contentWidth={1120}
      header={
        <LayoutHeader hasDivider>
          <VStack gap={1}>
            <Heading level={1}>Settings</Heading>
            <Text color="secondary">
              When a test gets a warning, how repeat tests are grouped, what a PASS needs, and the jigs.
            </Text>
          </VStack>
        </LayoutHeader>
      }
      content={
        <LayoutContent role="main" padding={4}>
          <VStack gap={4}>
            {restartNeeded.length > 0 && (
              <Banner
                status="warning"
                title="Restart the app to finish"
                description="The jig and sync changes are saved and apply after a restart."
                isDismissable
                onDismiss={() => setRestartNeeded([])}
                collapsible={false}
              />
            )}

            <SettingsSection
              title="Voltage limits"
              isNarrow={isNarrow}
              description="A test at or below the red limit gets a red warning; below the amber limit, an amber one. The voltage graph draws these as dashed lines.">
              <VStack gap={6}>
                <VoltageFields
                  title="Battery voltage"
                  limits={rules.battery_voltage}
                  onChange={v => updateRules({battery_voltage: v})}
                  isReadOnly={isReadOnly}
                />
                <VoltageFields
                  title="Return voltage"
                  limits={rules.return_voltage}
                  onChange={v => updateRules({return_voltage: v})}
                  amberFallback={14}
                  isReadOnly={isReadOnly}
                />
              </VStack>
            </SettingsSection>

            <Divider />

            <SettingsSection
              title="Battery, power and radio"
              isNarrow={isNarrow}
              description="More limits on what the jig measures. Each catches something the jig's own PASS can miss, such as a nearly empty battery that still passes.">
              <VStack gap={6}>
                <LevelFields
                  title="Battery capacity"
                  limits={rules.battery_capacity}
                  red={{key: 'red_below', label: 'Red below', fallback: 20}}
                  amber={{key: 'amber_below', label: 'Amber below', fallback: 80}}
                  units="%"
                  step={1}
                  onChange={v => updateRules({battery_capacity: v})}
                  isReadOnly={isReadOnly}
                />
                <LevelFields
                  title="Current draw"
                  description="The size of the draw (the jig writes it as a negative number)."
                  limits={rules.current_draw}
                  red={{key: 'red_above', label: 'Red above', fallback: 100}}
                  amber={{key: 'amber_above', label: 'Amber above', fallback: 60}}
                  units="mA"
                  step={1}
                  onChange={v => updateRules({current_draw: v})}
                  isReadOnly={isReadOnly}
                />
                <LevelFields
                  title="Charge current"
                  description="Red below 0 means the battery drains instead of charging. No warning when the jig did not measure it."
                  limits={rules.charge_current}
                  red={{key: 'red_below', label: 'Red below', fallback: 0}}
                  amber={{key: 'amber_below', label: 'Amber below', fallback: 44}}
                  units="mA"
                  step={1}
                  onChange={v => updateRules({charge_current: v})}
                  isReadOnly={isReadOnly}
                />
                <VStack gap={2}>
                  <LevelHeading level="amber" label="Weak radio link" />
                  <OptionalNumber
                    label="Warn when LQI is below"
                    value={rules.lqi_below}
                    onChange={v => updateRules({lqi_below: v})}
                    fallback={70}
                    step={1}
                    min={0}
                    isReadOnly={isReadOnly}
                  />
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="Large calibration offset" />
                  <Text type="supporting" color="secondary">
                    Off until the jig's own limit is known. Checks every offset column, either sign.
                  </Text>
                  <OptionalNumber
                    label="Warn above"
                    value={rules.calibration_offset_above}
                    onChange={v => updateRules({calibration_offset_above: v})}
                    fallback={0.75}
                    units="°"
                    step={0.05}
                    min={0}
                    isReadOnly={isReadOnly}
                  />
                </VStack>
              </VStack>
            </SettingsSection>

            <Divider />

            <SettingsSection
              title="Other warnings"
              isNarrow={isNarrow}
              description="Firmware, humidity, a dead sensor, a changed PCB, and wings that keep coming back.">
              <VStack gap={6}>
                <VStack gap={2}>
                  <LevelHeading level="red" label="Old firmware" />
                  <HStack gap={3} vAlign="end">
                    <TextInput
                      label="Warn when older than"
                      description="Red: the wing will not read on SmartCage. Amber when the version cannot be read."
                      value={rules.firmware_min ?? ''}
                      placeholder="1.03.01"
                      onChange={v => updateRules({firmware_min: v.trim() === '' ? null : v})}
                      width={280}
                      isReadOnly={isReadOnly}
                    />
                  </HStack>
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="High humidity" />
                  <OptionalNumber
                    label="Warn above"
                    value={rules.humidity_above}
                    onChange={v => updateRules({humidity_above: v})}
                    fallback={50}
                    units="%"
                    step={1}
                    min={0}
                    isReadOnly={isReadOnly}
                  />
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="Sensor not reading" />
                  <Switch
                    label="Warn when humidity reads 0 % or temperature reads -20 °C or lower"
                    value={rules.sensor_not_reading}
                    onChange={v => updateRules({sensor_not_reading: v})}
                    isDisabled={isReadOnly}
                  />
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="PCB changed" />
                  <Switch
                    label="Warn when the MAC address differs from the wing's previous test"
                    value={rules.mac_change}
                    onChange={v => updateRules({mac_change: v})}
                    isDisabled={isReadOnly}
                  />
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="Frequent failures/replacements" />
                  <Switch
                    label="Warn when a wing comes back often"
                    value={ff != null}
                    onChange={on => updateRules({frequent_failures: on ? {count: 3, days: 90} : null})}
                    isDisabled={isReadOnly}
                  />
                  {ff != null && (
                    <HStack gap={4} wrap="wrap">
                      <NumberInput
                        label="Failures/replacements"
                        value={ff.count}
                        onChange={v => updateRules({frequent_failures: {...ff, count: Math.max(1, Math.round(v))}})}
                        min={1}
                        width={180}
                        isReadOnly={isReadOnly}
                      />
                      <NumberInput
                        label="Within"
                        value={ff.days}
                        onChange={v => updateRules({frequent_failures: {...ff, days: Math.max(1, Math.round(v))}})}
                        units="days"
                        min={1}
                        width={180}
                        isReadOnly={isReadOnly}
                      />
                    </HStack>
                  )}
                </VStack>
                <VStack gap={2}>
                  <LevelHeading level="amber" label="Same issue as before" />
                  <Text type="supporting" color="secondary">
                    Warn when low voltage was also recorded in an earlier failure/replacement.
                    "Red only" is quieter: only red-level voltages count.
                  </Text>
                  <HStack>
                    <SegmentedControl
                      label="Same issue as before"
                      value={toRepeatChoice(rules.repeat_issue)}
                      onChange={v => !isReadOnly && updateRules({repeat_issue: fromRepeatChoice(v as RepeatChoice)})}
                      isDisabled={isReadOnly}>
                      <SegmentedControlItem value="off" label="Off" />
                      <SegmentedControlItem value="any" label="Any level" />
                      <SegmentedControlItem value="red" label="Red only" />
                    </SegmentedControl>
                  </HStack>
                </VStack>
              </VStack>
            </SettingsSection>

            <Divider />

            <SettingsSection
              title="Failures and PASS"
              isNarrow={isNarrow}
              description="How repeat tests of a wing are grouped, and which approvals a PASS needs.">
              <VStack gap={6}>
                <NumberInput
                  label="Group tests closer together than"
                  description="Tests of the same wing within this time count as one failure/replacement."
                  value={form.failure_gap_hours}
                  onChange={v => update({failure_gap_hours: v})}
                  units="hours"
                  min={0.5}
                  step={1}
                  width={220}
                  isReadOnly={isReadOnly}
                />
                <CheckboxList
                  label="PASS needs these approvals"
                  description="Untick all to hide PASS/FAIL."
                  value={form.pass_requires}
                  onChange={v => update({pass_requires: APPROVALS.map(([k]) => k).filter(k => v.includes(k))})}
                  isReadOnly={isReadOnly}>
                  {APPROVALS.map(([key, label]) => (
                    <CheckboxListItem key={key} value={key} label={label} />
                  ))}
                </CheckboxList>
              </VStack>
            </SettingsSection>

            <Divider />

            <SettingsSection
              title="Jigs"
              isNarrow={isNarrow}
              description="The test jigs the app reads over SSH, and how often. Changes here apply after a restart.">
              <VStack gap={6}>
                {form.jigs.map((jig, i) => (
                  <VStack gap={6} key={i}>
                    <JigFields
                      jig={jig}
                      index={i}
                      onChange={j => update({jigs: form.jigs.map((old, k) => (k === i ? j : old))})}
                      onRemove={() => update({jigs: form.jigs.filter((_, k) => k !== i)})}
                      isReadOnly={isReadOnly}
                    />
                    <Divider />
                  </VStack>
                ))}
                <HStack gap={4} vAlign="end" wrap="wrap">
                  {!isReadOnly && (
                    <Button
                      label="Add jig"
                      variant="secondary"
                      onClick={() =>
                        update({jigs: [...form.jigs, {name: `Jig ${form.jigs.length + 1}`, host: '', username: '', password: ''}]})
                      }
                    />
                  )}
                  <StackItem size="fill">
                    <HStack hAlign="end">
                      <NumberInput
                        label="Check the jigs every"
                        value={form.sync_interval_seconds}
                        onChange={v => update({sync_interval_seconds: v})}
                        units="seconds"
                        min={1}
                        width={220}
                        isReadOnly={isReadOnly}
                      />
                    </HStack>
                  </StackItem>
                </HStack>
              </VStack>
            </SettingsSection>
          </VStack>
        </LayoutContent>
      }
      footer={
        isReadOnly ? undefined : (
          <LayoutFooter hasDivider padding={3} label="Save settings">
            <VStack gap={3}>
              {saveError != null && (
                <Banner status="error" title="Not saved" description={saveError} collapsible={false} />
              )}
              <HStack gap={2} vAlign="center">
                <StackItem size="fill">
                  <HStack gap={2} vAlign="center">
                    <StatusDot
                      variant={isChanged ? 'warning' : 'success'}
                      label={isChanged ? 'Unsaved changes' : 'Saved'}
                    />
                    <Text color="secondary">
                      {isChanged ? 'You have unsaved changes.' : (savedNote ?? 'No unsaved changes.')}
                    </Text>
                  </HStack>
                </StackItem>
                <Button
                  label="Undo changes"
                  variant="secondary"
                  isDisabled={!isChanged}
                  onClick={() => {
                    setForm(loaded.settings);
                    setSaveError(null);
                  }}
                />
                <Button label="Save" variant="primary" isDisabled={!isChanged} onClick={askPassword} />
              </HStack>
            </VStack>
            <Dialog isOpen={isAskingPassword} onOpenChange={setIsAskingPassword} width={420} purpose="form">
              <form
                onSubmit={e => {
                  e.preventDefault();
                  void save();
                }}>
                <Layout
                  header={
                    <DialogHeader
                      title="Enter the settings password"
                      subtitle="Saving changes the warnings and jigs for everyone using the app."
                      onOpenChange={setIsAskingPassword}
                    />
                  }
                  content={
                    <LayoutContent>
                      <TextInput
                        label="Password"
                        type="password"
                        value={password}
                        onChange={v => {
                          setPassword(v);
                          setPasswordError(null);
                        }}
                        status={passwordError != null ? {type: 'error', message: passwordError} : undefined}
                        autoComplete="current-password"
                        hasAutoFocus
                      />
                    </LayoutContent>
                  }
                  footer={
                    <LayoutFooter>
                      <HStack gap={2} hAlign="end">
                        <Button label="Cancel" variant="secondary" onClick={() => setIsAskingPassword(false)} />
                        <Button label="Save settings" variant="primary" type="submit" isLoading={isSaving} />
                      </HStack>
                    </LayoutFooter>
                  }
                />
              </form>
            </Dialog>
          </LayoutFooter>
        )
      }
    />
  );
}
