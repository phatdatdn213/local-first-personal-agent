// Project visible combat changes without changing the combat state or timers.
export function battleEffects(previous, next) {
  const effects = {};
  for (const id of ['player', 'enemy']) {
    const before = previous.actors[id];
    const after = next.actors[id];
    const hp = after.hp - before.hp;
    const armor = after.shield - before.shield;
    const charge = after.bolts - before.bolts;
    const cast = previous.current === id && next.current === id && previous.round === next.round &&
      !previous.cast && next.cast && previous.captureTried === next.captureTried;
    if (hp < 0) effects[id] = { kind: 'hit', text: `−${-hp} HP` };
    else if (hp > 0) effects[id] = { kind: 'heal', text: `+${hp} HP` };
    else if (armor > 0) effects[id] = { kind: 'ward', text: `+${armor} Giáp` };
    else if ((after.statusWard && !before.statusWard) || after.ward > before.ward) effects[id] = { kind: 'ward', text: 'Chặn' };
    else if (cast) effects[id] = { kind: 'skill', text: '' };
    else if (charge > 0) effects[id] = { kind: 'skill', text: `+${charge} Sấm` };
  }
  return effects;
}


export function impactEffect({ kind, amount, text: caption }) {
  const text = {
    hit: `−${amount} HP`,
    heal: `+${amount} HP`,
    miss: 'MISS',
    zero: '0 HP',
    block: amount ? `Đỡ ${amount}` : 'CHẶN',
    poison: amount ? `Độc −${amount} HP` : 'NHIỄM ĐỘC', bleed: amount ? `Máu −${amount} HP` : 'XUẤT HUYẾT', silence: 'CÂM LẶNG', stun: 'CHOÁNG',
  };
  return { kind, text: caption ?? text[kind] };
}


export function replayImpacts(actors, impacts) {
  return impacts.map((event) => {
    const prior = actors[event.actor];
    const updated = { ...prior, hp: event.hp, armor: event.armor, ailments: event.ailments,
      counters: { ...prior.counters, shield: event.armor } };
    actors = { ...actors, [event.actor]: updated };
    if (event.consumed) {
      const { actor, type, amount } = event.consumed;
      const source = actors[actor];
      actors = { ...actors, [actor]: { ...source,
        counters: { ...source.counters, [type]: Math.max(0, source.counters[type] - amount) } } };
    }
    return { event, actors };
  });
}
