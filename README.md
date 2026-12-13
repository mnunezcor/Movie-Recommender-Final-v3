# Movie Recommender

A Streamlit movie discovery app powered by MovieLens data and a hybrid recommendation pipeline.

## Features
1. Select preferred genres.
2. Search or browse movies you have enjoyed.
3. Explore personalized recommendations and refine them with feedback (Like, Dislike, Not Seen, and Watchlist).
4. Save and download a watchlist.

## Recommendation approach
- KNN collaborative filtering based on MovieLens ratings.
- Content-based similarity using movie genres and Tag Genome information.
- A 50/50 combination of collaborative and content similarity scores.
- XGBoost reranking using the five model features.
- A penalty for similarity to movies marked Dislike.
- Selected-genre matching is used to filter and prioritize results.

## Project structure
- `app.py`: Streamlit user interface.
- `hybrid.py`: hybrid candidate generation and XGBoost reranking.
- `posters.py`: TMDb poster lookup.
- `data/deploy/movie_catalog.csv`: deployment movie catalog.
- `models/`: precomputed KNN/content neighbors and trained XGBoost model.
- `train_*.py`, `prepare_deploy.py`: model/data preparation scripts.

## Run locally
```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

## TMDb posters (optional)
Create `.streamlit/secrets.toml` locally:
```toml
TMDB_API_KEY = "your_actual_tmdb_api_key"
```
For Streamlit Community Cloud, add the same key under **App settings → Secrets**.

Do not commit API keys or secrets.

## Data and model files
The `models/` files are precomputed artifacts. You do not need the original raw MovieLens files to run the deployed app. The training scripts are included for reproducibility, but running them requires the corresponding raw MovieLens datasets.
