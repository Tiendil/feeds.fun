<template>
  <div class="flex text-lg">
    <div class="ffun-body-list-icon-column flex items-center justify-center">
      <a
        v-if="subscribed"
        href="#"
        @click.prevent="feedsStore.unsubscribe(feed.id)"
        title="Unsubscribe from this feed"
        class="text-red-500 hover:text-red-600 flex items-center justify-center">
        <icon icon="x" />
      </a>

      <a
        v-else
        href="#"
        @click.prevent="feedsStore.subscribe(feed.url)"
        title="Subscribe to this feed"
        class="text-green-600 hover:text-green-700 flex items-center justify-center">
        <icon icon="plus" />
      </a>
    </div>

    <body-list-favicon-column
      :url="feed.url"
      class="flex items-center justify-center" />

    <div class="flex-grow">
      <external-url
        class="ffun-normal-link"
        :url="feed.url"
        :text="purifiedTitle" />
    </div>
  </div>

  <body-list-entry-body
    class="ml-8"
    :url="null"
    :title="null"
    :loading="false"
    :text="feed.description"
    :references="[]" />
</template>

<script lang="ts" setup>
  import {computed} from "vue";
  import type * as t from "@/logic/types";
  import * as utils from "@/logic/utils";
  import {useGlobalSettingsStore} from "@/stores/globalSettings";
  import {useFeedsStore} from "@/stores/feeds";

  const feedsStore = useFeedsStore();

  const properties = defineProps<{
    feed: t.CollectionFeedInfo;
  }>();

  const globalSettings = useGlobalSettingsStore();

  const subscribed = computed(() => properties.feed.id in feedsStore.feeds);

  const purifiedTitle = computed(() => {
    return utils.purifyTitle(properties.feed.title);
  });
</script>

<style scoped></style>
