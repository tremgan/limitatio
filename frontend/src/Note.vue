<script setup>
// Same shape as a verdict block, because a refusal to answer is an answer.
defineProps({ note: { type: Object, required: true } });
const COLOUR = { violated: "danger", unknown: "warning", satisfied: "success" };
</script>

<template>
  <VaCard class="mb">
    <VaCardTitle>
      <VaChip :color="COLOUR[note.cls]" size="small">{{ note.label }}</VaChip>
    </VaCardTitle>
    <VaCardContent><p>{{ note.text }}</p></VaCardContent>
  </VaCard>
</template>
