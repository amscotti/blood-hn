# blood-hn

A small command-line example for trying asynchronous code in [Blood](https://blood-lang.org). It fetches the top stories from [Hacker News](https://news.ycombinator.com/) using the [Hacker News API from Firebase](https://github.com/HackerNews/API) and prints them in order, with each title as a clickable link to the story.

This project is the Blood version of the [Bun](https://github.com/amscotti/hn-node) and [C#](https://github.com/amscotti/hn-top) implementations.

## Running

### With Docker

Docker is the easiest way to run it. The image installs the Blood compiler and Clang, runs the tests, and builds the app, so you don't need to set up Blood yourself.

```bash
docker build -t blood-hn .
docker run --rm --init -t blood-hn -n 10
```

The image builds for `linux/amd64` and `linux/arm64`. `--init` lets Ctrl-C stop the container right away.

### With Blood

Requires [Blood](https://github.com/anomalyco/blood/releases) 0.0.22 and Clang 16 or newer. [mise](https://mise.jdx.dev) can install the compiler with `mise use github:anomalyco/blood@0.0.22`; Clang is installed separately.

```bash
blood pkg fetch
blood build --release blood_hn.main -o ./blood-hn
./blood-hn -n 10
```

### Command Line Arguments

```
  -n, --number <N>    Number of top stories to show (default: 5, max: 500)

  -u, --source-urls   Show raw source URLs

  -h, --help          Show help

  -v, --version       Show version
```

### Example Output

```
Judge bans Meta glasses in the Netherlands
score: 1082	comments: 546	user: Vinnl
url: https://news.ycombinator.com/item?id=51036197

Jensen Huang says Nvidia will now be a frontier AI model company
score: 670	comments: 413	user: theanonymousone
url: https://news.ycombinator.com/item?id=51036170
```

Titles are bold and link to the story (or to its Hacker News discussion when the story has no URL). Terminal control characters in titles and URLs are removed before printing.

## How the async part works

The app first fetches the list of top story ids. It then builds one request per story and passes them to `http.Client.execute_all`, which runs them concurrently with at most 64 requests in flight and returns one result per request in the same order. Each result is decoded on its own: deleted stories (a JSON `null`) are skipped, and a story that fails is reported as a warning on stderr without stopping the others. The HTTP client is provided once in `main` with `provide { http.Client.Host }`, and the fetch functions declare `needs { http.Client }`.

## Development

```bash
blood check
blood test
blood lint
```

The tests start a local mock Hacker News server and check that stories come back in order, deleted stories are skipped, a story that returns HTTP 500 doesn't stop the rest, and titles are clickable.
