<template>
  <div
    v-if="purifiedHtml"
    v-html="purifiedHtml" />
  <div v-else-if="fallback">{{ fallback }}</div>
</template>

<script lang="ts" setup>
  import {computed} from "vue";
  import * as utils from "@/logic/utils";

  const properties = defineProps<{
    html: string | null;
    fallback?: string;
  }>();

  const purifiedHtml = computed(() => utils.purifyBody(properties.html));
</script>
