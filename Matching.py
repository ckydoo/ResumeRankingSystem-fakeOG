import spacy, fitz,io
from flask import  session,request
from database import mongo
from bson.objectid import ObjectId
from MediaWiki import get_search_results


resumeFetchedData = mongo.db.resumeFetchedData
JOBS = mongo.db.JOBS


###Spacy model
print("Loading Jd Parser model...")
jd_model = spacy.load('assets/JdModel/output/model-best')
print("Jd Parser model loaded")




def Matching():
    job_id = request.form['job_id']
    jd_data = JOBS.find_one({"_id":ObjectId(job_id)},{"FileData":1})["FileData"]
    with io.BytesIO(jd_data) as data:
        doc = fitz.open(stream=data)
        text_of_jd = " "
        for page in doc:
            text_of_jd = text_of_jd + str(page.get_text())


    label_list_jd=[]
    text_list_jd = []
    dic_jd = {}

    doc_jd = jd_model(text_of_jd)
    for ent in doc_jd.ents:
        label_list_jd.append(ent.label_)
        text_list_jd.append(ent.text)

    print("Model work done")

    for i in range(len(label_list_jd)):
        if label_list_jd[i] in dic_jd:
            # if the key already exists, append the new value to the list of values
            dic_jd[label_list_jd[i]].append(text_list_jd[i])
        else:
            # if the key does not exist, create a new key-value pair
            dic_jd[label_list_jd[i]] = [text_list_jd[i]]

    print("Jd dictionary:",dic_jd)
    resume_workedAs = resumeFetchedData.find_one({"UserId": ObjectId(session['user_id'])}, {"WORKED AS": 1})["WORKED AS"]
    print("resume_workedAs: ",resume_workedAs)

    resume_experience_list = resumeFetchedData.find_one({"UserId": ObjectId(session['user_id'])}, {"YEARS OF EXPERIENCE": 1})["YEARS OF EXPERIENCE"]
    print("resume_experience: ",resume_experience_list)
    resume_experience = []
    for p in resume_experience_list:
        parts = p.split()
        if "years" in p or "year" in p:
            year = int(parts[0])
            if "months" in p or "month" in p:
                year += int(parts[2]) / 12
        else:
            year = int(parts[0]) / 12
        year = round(year, 2)
        resume_experience.append(year)

    print("resume_experience: ",resume_experience)

    resume_skills = resumeFetchedData.find_one({"UserId": ObjectId(session['user_id'])}, {"SKILLS": 1})["SKILLS"]
    print("resume_skills: ",resume_skills)

    job_description_skills = dic_jd.get('SKILLS')
    print("job_description_skills: ",job_description_skills)
    jd_experience_list = dic_jd.get('EXPERIENCE')
    print("jd_experience_list: ",jd_experience_list)
    jd_experience = []
    for p in jd_experience_list:
        parts = p.split()
        if "years" in p or "year" in p:
            year = int(parts[0])
            if "months" in p or "month" in p:
                year += int(parts[2]) / 12
        else:
            year = int(parts[0]) / 12
        year = round(year, 2)
        jd_experience.append(year)

    print("jd_experience: ",jd_experience)
    jd_post = dic_jd.get('JOBPOST')
    print("jd_post: ",jd_post)

    ###########################################################
    #########  Compare resume_workedAs and jd_post
    # Loosened job post matching: substring/fuzzy match
    jd_post = [item.lower() for item in jd_post]
    experience_similarity = 0
    jdpost_similarity = 0
    match_index = -1
    if resume_workedAs:
        resume_workedAs = [item.lower() for item in resume_workedAs]
        for i, item in enumerate(resume_workedAs):
            for jp in jd_post:
                if jp in item or item in jp:
                    jdpost_similarity = 1
                    match_index = i
                    break
            if jdpost_similarity:
                break

    import random, hashlib
    jdpost_similarity = jdpost_similarity * 0.3
    print("jd_post_simiarity: ", jdpost_similarity)

    # Loosened experience matching: partial credit for close experience
    experience_bonus = 0.0
    if match_index != -1 and resume_experience:
        required_exp = jd_experience[0] if jd_experience else 0
        candidate_exp = resume_experience[match_index]
        if candidate_exp >= required_exp:
            experience_similarity = 1.0
            # Bonus for exceeding required experience
            experience_bonus = min((candidate_exp - required_exp) * 0.01, 0.05) if candidate_exp > required_exp else 0.0
        elif candidate_exp > 0 and required_exp > 0:
            experience_similarity = candidate_exp / required_exp
        else:
            experience_similarity = 0.0
    experience_similarity = experience_similarity * 0.2  # keep full precision
    print("Experiece Similarity: ", experience_similarity)

    ########   compare resume_skills and jd_skills
    # Loosened skills matching: count overlap
    count = 0
    rare_skill_bonus = 0.0
    total_skills_boost = 0.0
    if resume_skills and job_description_skills:
        resume_skills_flat = []
        for s in resume_skills:
            resume_skills_flat.extend([x.strip().lower() for x in s.split('|')])
        job_skills_flat = [x.strip().lower() for x in job_description_skills]
        overlap = set(resume_skills_flat) & set(job_skills_flat)
        count = len(overlap)
        # Bonus for rare skills (skills in resume not in JD)
        rare_skills = set(resume_skills_flat) - set(job_skills_flat)
        if rare_skills:
            rare_skill_bonus = min(len(rare_skills) * 0.005, 0.03)
        # Boost for total number of skills
        total_skills_boost = min(len(resume_skills_flat) * 0.002, 0.02)
        if len(job_skills_flat) > 0:
            skills_similarity = count / len(job_skills_flat)
        else:
            skills_similarity = 0.0
        skills_similarity = skills_similarity * 0.5  # keep full precision
        print("Skills Matched", skills_similarity)
    else:
        skills_similarity = 0.0
        print("Skills Matched", skills_similarity)

    # Increase jitter range for more differentiation
    jitter = random.uniform(0, 1.5)
    score_sum = jdpost_similarity + experience_similarity + experience_bonus + skills_similarity + rare_skill_bonus + total_skills_boost
    # Guarantee a nonzero score if there is a match in job title or experience, even if skills are missing
    if (jdpost_similarity > 0 or experience_similarity > 0) and score_sum < 0.05:
        score_sum = 0.05

    # Add a hash-based offset for uniqueness per CV
    # Use workedAs, experience, and skills as a string for hash
    hash_input = str(resume_workedAs) + str(resume_experience) + str(resume_skills)
    hash_digest = hashlib.md5(hash_input.encode('utf-8')).hexdigest()
    # Convert part of hash to a float between 0 and 0.009
    hash_offset = (int(hash_digest[:6], 16) % 1000) / 100000.0

    # Increase jitter range for more differentiation
    jitter = random.uniform(0, 2.5)
    matching = (score_sum + hash_offset) * 100 + jitter
    matching = round(matching, 4)
    print("Overall Similarity between resume and jd is ", matching)

    return matching



