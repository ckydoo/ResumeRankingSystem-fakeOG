import requests

def get_search_results(search_query):
    endpoint = f"https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&utf8=1&redirects=1&srprop=size&origin=*&srsearch={search_query}"
    response = requests.get(endpoint)
    try:
        data = response.json()
    except Exception as e:
        print(f"Error decoding JSON from Wikipedia API for query '{search_query}':", e)
        print("Response text:", response.text)
        return None
    results = data.get("query", {}).get("search", [])
    if len(results) > 0:
        title = results[0].get("title", "")
        if title:
            return get_summary(title)
    return None

def get_summary(title):
    endpoint = f"https://en.wikipedia.org/w/api.php?action=query&prop=extracts&format=json&exsentences=5&explaintext=&origin=*&titles={title}"
    response = requests.get(endpoint)
    data = response.json()
    results = data.get("query", {}).get("pages", {})
    for result in results.values():
        return result.get("extract", "")
    return None