<template>
  <div>
    <h3>
      <favicon-element
        :url="feed.url"
        class="w-5 h-5 mx-1 mb-1 inline align-middle" />

      <external-url
        class="ffun-normal-link"
        :url="feed.url"
        :text="utils.purifyTitle(feed.title)" />
    </h3>

    <sanitized-html
      class="prose max-w-none mb-1"
      :html="feed.description" />

    <ul class="list-disc list-inside">
      <li
        v-for="entry in feed.entries"
        :key="entry.url">
        <external-url
          class="ffun-normal-link"
          :url="entry.url"
          :text="utils.purifyTitle(entry.title)" />
      </li>
    </ul>
  </div>
</template>

<script lang="ts" setup>
  import type * as t from "@/logic/types";
  import * as utils from "@/logic/utils";

  defineProps<{feed: t.FeedInfo}>();
</script>
