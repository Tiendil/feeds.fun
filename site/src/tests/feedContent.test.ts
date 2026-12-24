import {mount} from "@vue/test-utils";
import {describe, expect, it} from "vitest";

import FeedInfo from "@/components/FeedInfo.vue";
import SanitizedHtml from "@/components/SanitizedHtml.vue";
import EntryBody from "@/components/body_list/EntryBody.vue";
import {feedInfoFromJSON} from "@/logic/types";
import ExternalUrl from "@/values/ExternalUrl.vue";

describe("FeedInfo", () => {
  const url = "https://example.com/feed?a=1&amp;b=2";

  function preview(title: string, description: string) {
    const feed = feedInfoFromJSON({url, title, description, entries: [], isLinked: false});

    return mount(FeedInfo, {
      props: {feed},
      global: {components: {ExternalUrl, SanitizedHtml}, stubs: {FaviconElement: true, Icon: true}}
    });
  }

  it("preserves formatting and removes event handlers from discovered feed descriptions", () => {
    const wrapper = preview("News", '<strong>Daily</strong><img alt="Cover" onerror="">');

    expect(wrapper.get("strong").text()).toBe("Daily");
    expect(wrapper.get('img[alt="Cover"]').attributes()).not.toHaveProperty("onerror");
  });

  it("renders encoded markup in titles as literal text", () => {
    const wrapper = preview("<i>News</i> &lt;b&gt;", "");

    expect(wrapper.get("a").text()).toBe("News <b>");
    expect(wrapper.find("b").exists()).toBe(false);
  });

  it("displays the feed URL literally when sanitization removes the whole title", () => {
    const wrapper = preview("<img alt='Title'>", "");

    expect(wrapper.get("a").text()).toBe(url);
  });
});

describe("EntryBody", () => {
  function renderBody(text: string | null) {
    return mount(EntryBody, {
      props: {text, loading: false, title: "News <b>", url: "https://example.com", references: []},
      global: {components: {SanitizedHtml}, stubs: {BodyListReferences: true, BodyListEntryCover: true}}
    });
  }

  it("renders the expanded title as literal text", () => {
    const wrapper = renderBody("Body");

    expect(wrapper.get("a").text()).toBe("News <b>");
    expect(wrapper.find("b").exists()).toBe(false);
  });

  it.each([null, "<script></script>"])("shows the missing description message for %j", (text) => {
    expect(renderBody(text).text()).toContain("No description");
  });
});

describe("SanitizedHtml", () => {
  it("renders the fallback as plain text", () => {
    const wrapper = mount(SanitizedHtml, {props: {html: null, fallback: "<b>Empty</b>"}});

    expect(wrapper.text()).toBe("<b>Empty</b>");
    expect(wrapper.find("b").exists()).toBe(false);
  });
});
