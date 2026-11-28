<script setup>
import Icon from './Icon.vue'

defineProps({ title: String, icon: String, info: String, subtitle: String })
</script>

<template>
  <section class="card panel">
    <header>
      <Icon v-if="icon" :name="icon" :size="15" class="ico" />
      <div class="titles">
        <span class="eyebrow">{{ title }}</span>
        <span v-if="subtitle" class="sub muted">{{ subtitle }}</span>
      </div>
      <slot name="actions" />
      <span v-if="info" class="info" tabindex="0" :aria-label="info">
        <Icon name="info" :size="14" />
        <span class="tip card">{{ info }}</span>
      </span>
    </header>
    <slot />
  </section>
</template>

<style scoped>
.panel { display: flex; flex-direction: column; gap: 12px; padding: 14px; min-width: 0; }
header { display: flex; align-items: center; gap: 8px; min-height: 20px; }
.ico { color: var(--ink-2); flex: none; }
.titles { display: flex; flex-direction: column; flex: 1; min-width: 0; }
.sub { font-size: 12px; }
.info { position: relative; color: var(--muted); display: inline-flex; cursor: help; }
.info .tip {
  display: none; position: absolute; right: -6px; top: 22px; z-index: 20; width: 260px; padding: 10px 12px;
  font-size: 12px; line-height: 1.45; color: var(--ink-2); text-transform: none; letter-spacing: 0; font-weight: 400;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
}
.info:hover .tip, .info:focus .tip { display: block; }
</style>
