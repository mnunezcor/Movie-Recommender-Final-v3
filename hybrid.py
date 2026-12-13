from pathlib import Path
from functools import lru_cache

import numpy as np
import pandas as pd
from xgboost import XGBClassifier

MODEL_DIR = Path("models")
CATALOG_PATH = Path("data/deploy/movie_catalog.csv")

KNN_WEIGHT = 0.5
CONTENT_WEIGHT = 0.5
NEGATIVE_WEIGHT = 0.5

FEATURES = [
    "knn_score",
    "content_score",
    "hybrid_score",
    "log_rating_count",
    "seed_count",
]


@lru_cache(maxsize=1)
def load_models():
    """Load the trained model and neighbor tables once."""
    dtypes = {
        "movieId": "int32",
        "neighborId": "int32",
        "similarity": "float32",
    }

    knn = pd.read_csv(
        MODEL_DIR / "knn_neighbors_full.csv",
        dtype=dtypes,
    ).set_index("movieId")

    content = pd.read_csv(
        MODEL_DIR / "content_neighbors_full.csv",
        dtype=dtypes,
    ).set_index("movieId")

    movies = pd.read_csv(CATALOG_PATH)
    xgb = XGBClassifier()
    xgb.load_model(MODEL_DIR / "xgboost_ranker.json")

    return knn, content, movies, xgb


def get_scores(neighbors, seed_movies):
    """Aggregate neighbor similarity scores across selected seed movies."""
    if not seed_movies:
        return pd.Series(dtype="float32")

    available = list(set(seed_movies) & set(neighbors.index))
    if not available:
        return pd.Series(dtype="float32")

    selected = neighbors.loc[available]
    # Divide by the number of supplied seeds, not only seeds present in
    # the neighbor table, so missing seed rows contribute zero consistently.
    return selected.groupby("neighborId")["similarity"].sum() / len(seed_movies)


def _genre_matches(genres_value, selected_genres):
    movie_genres = {
        genre for genre in str(genres_value or "").split("|")
        if genre and genre != "(no genres listed)"
    }
    return len(movie_genres.intersection(selected_genres))


def recommend_hybrid(
    liked_movies,
    disliked_movies=None,
    exclude_movies=None,
    top_n=10,
    selected_genres=None,
):
    """
    Generate hybrid candidates and re-rank them with XGBoost.

    Genre handling:
    - No selected genres: no genre filtering or prioritization.
    - Selected genres: retain every candidate matching at least one selected
      genre, and rank candidates matching more selected genres first.
    """
    knn, content, movies, xgb = load_models()

    liked_movies = list(dict.fromkeys(int(mid) for mid in liked_movies))
    disliked_movies = list(dict.fromkeys(int(mid) for mid in (disliked_movies or [])))
    exclude_movies = list(dict.fromkeys(int(mid) for mid in (exclude_movies or [])))
    selected_genres = {
        str(genre) for genre in (selected_genres or [])
        if str(genre).strip()
    }

    disliked_set = set(disliked_movies)
    liked_movies = [mid for mid in liked_movies if mid not in disliked_set]
    if not liked_movies:
        return pd.DataFrame()

    # 1. Generate scores from both recommenders.
    knn_scores = get_scores(knn, liked_movies)
    content_scores = get_scores(content, liked_movies)
    candidate_ids = knn_scores.index.union(content_scores.index)

    if len(candidate_ids) == 0:
        return pd.DataFrame()

    candidates = pd.DataFrame({
        "movieId": candidate_ids.astype(int),
        "knn_score": knn_scores.reindex(candidate_ids, fill_value=0).to_numpy(),
        "content_score": content_scores.reindex(candidate_ids, fill_value=0).to_numpy(),
    })

    # 2. Original equal-weight hybrid score.
    candidates["hybrid_score"] = (
        KNN_WEIGHT * candidates["knn_score"]
        + CONTENT_WEIGHT * candidates["content_score"]
    )

    # 3. Exclude selected seeds, dislikes, and previously shown titles.
    excluded = set(liked_movies + disliked_movies + exclude_movies)
    candidates = candidates[~candidates["movieId"].isin(excluded)].copy()
    if candidates.empty:
        return pd.DataFrame()

    # 4. Add catalog information.
    candidates = candidates.merge(
        movies[["movieId", "title", "genres", "rating_count"]],
        on="movieId",
        how="inner",
    )
    if candidates.empty:
        return pd.DataFrame()

    # 5. Genre match count: multi-genre matches are prioritized, but a
    # candidate matching only one selected genre remains eligible.
    if selected_genres:
        candidates["genre_match_count"] = candidates["genres"].apply(
            lambda value: _genre_matches(value, selected_genres)
        )
        candidates = candidates[candidates["genre_match_count"] > 0].copy()
        if candidates.empty:
            return pd.DataFrame()
    else:
        candidates["genre_match_count"] = 0

    candidates["log_rating_count"] = np.log1p(
        pd.to_numeric(candidates["rating_count"], errors="coerce").fillna(0)
    )
    candidates["seed_count"] = len(liked_movies)

    # 6. XGBoost preference score.
    candidates["xgboost_score"] = xgb.predict_proba(candidates[FEATURES])[:, 1]

    # 7. Penalize similarity to disliked movies.
    if disliked_movies:
        knn_negative = get_scores(knn, disliked_movies)
        content_negative = get_scores(content, disliked_movies)
        negative_scores = (
            KNN_WEIGHT * knn_negative
        ).add(
            CONTENT_WEIGHT * content_negative,
            fill_value=0,
        )
        candidates["negative_score"] = (
            candidates["movieId"].map(negative_scores).fillna(0)
        )
    else:
        candidates["negative_score"] = 0.0

    candidates["final_score"] = (
        candidates["xgboost_score"]
        - NEGATIVE_WEIGHT * candidates["negative_score"]
    )

    # 8. Rank by genre overlap first, then the trained model-adjusted score.
    results = (
        candidates
        .sort_values(
            ["genre_match_count", "final_score"],
            ascending=[False, False],
            kind="mergesort",
        )
        .head(top_n)
        .copy()
    )

    return results[
        [
            "movieId",
            "title",
            "genres",
            "genre_match_count",
            "hybrid_score",
            "xgboost_score",
            "final_score",
        ]
    ].reset_index(drop=True)


if __name__ == "__main__":
    results = recommend_hybrid(
        liked_movies=[2571, 260],
        disliked_movies=[480],
        top_n=10,
    )
    if results.empty:
        print("No recommendations were generated.")
    else:
        print("\n=== Hybrid + XGBoost Recommendations ===")
        print(results[["title", "hybrid_score", "xgboost_score", "final_score"]].to_string(index=False))
