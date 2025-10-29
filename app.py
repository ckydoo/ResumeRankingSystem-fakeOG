from flask import Flask, render_template, url_for, request, session, redirect, abort, jsonify
from database import mongo
from werkzeug.utils import secure_filename
import os,re
import spacy, fitz, io
from bson.objectid import ObjectId
from google.oauth2 import id_token
from google_auth_oauthlib.flow import Flow
from pip._vendor import cachecontrol
import google.auth
import pathlib
import requests
import uuid
from datetime import datetime




def allowedExtension(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ['docx','pdf']

def allowedExtensionPdf(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ['pdf']


   

app = Flask(__name__)


app.secret_key = "Resume_screening"
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
GOOGLE_CLIENT_ID = "31191602213-kr62o2dqpv7ej2trdpkapl8fh3vad76g.apps.googleusercontent.com"
client_secrets_file = os.path.join(pathlib.Path(__file__).parent, "client_secret.json") #verify this
flow = Flow.from_client_secrets_file(
    client_secrets_file=client_secrets_file,
    scopes=["https://www.googleapis.com/auth/userinfo.profile", "https://www.googleapis.com/auth/userinfo.email", "openid"],
    redirect_uri="http://127.0.0.1:5000/callback"
)






UPLOAD_FOLDER = 'static/uploaded_resumes'
app.config['UPLOAD_FOLDER']=UPLOAD_FOLDER

app.config['MONGO_URI']= 'mongodb+srv://joel:sitholenyashajoel@cluster0.wrnrbet.mongodb.net/ResumeRanking'


mongo.init_app(app)
resumeFetchedData = mongo.db.resumeFetchedData
Applied_EMP=mongo.db.Applied_EMP
IRS_USERS = mongo.db.IRS_USERS
JOBS = mongo.db.JOBS
auditTrail = mongo.db.auditTrail
resume_uploaded = False
from Job_post import job_post
app.register_blueprint(job_post,url_prefix="/HR1")

###Spacy model
print("Loading Resume Parser model...")
nlp = spacy.load('assets/ResumeModel/output/model-best')
print("Resune Parser model loaded")


@app.route('/')
def index():
    return render_template("index.html")

@app.route('/emp')
def emp():
    if 'user_id' in session and 'user_name' in session:
        return render_template("EmployeeDashboard.html")
    else:
        return render_template("index.html", errMsg="Login First")

@app.route('/login')
def login():
    log_audit(session.get('user_id'), "Login Attempt", endpoint="/login")
    authorization_url, state = flow.authorization_url()
    session["state"] = state
    return redirect(authorization_url)

@app.route("/callback")
def callback():
    try:
        flow.fetch_token(authorization_response=request.url)

        if not session.get("state") == request.args.get("state"):
            abort(500)  # State does not match!

        credentials = flow.credentials
        request_session = requests.session()
        cached_session = cachecontrol.CacheControl(request_session)
        token_request = google.auth.transport.requests.Request(session=cached_session)

        id_info = id_token.verify_oauth2_token(
            id_token=credentials._id_token,
            request=token_request,
            audience=GOOGLE_CLIENT_ID
        )
        result = IRS_USERS.find_one({"Email":id_info.get("email")},{"_id":1})
        if result == None:
            session['user_id'] = str(IRS_USERS.insert_one({"Name":id_info.get("name"),"Email":id_info.get("email"),"Google_id":id_info.get("sub")}).inserted_id)
            session['user_name'] = str(id_info.get("name"))
        else:
            session['user_id'] = str(result['_id'])
            session['user_name'] = str(id_info.get("name"))
        log_audit(session.get('user_id'), "Login Success", endpoint="/callback", status="Success")
        return redirect("/emp")
    except Exception as e:
        print("Exception in /callback:", e)
        return f"Internal Server Error: {e}", 500



@app.route('/signup', methods=["POST"])
def signup():
    if request.method == 'POST':
        name = str(request.form.get('name'))
        email = str(request.form.get('email'))
        password = str(request.form.get('password'))
        status = None
        status = IRS_USERS.insert_one({"Name":name,"Email":email,"Password":password})
        if status == None:
            return render_template("index.html",errMsg="Problem in user creation check data or try after some time")
        else:
            return render_template("index.html",successMsg="User Created Successfully!")
    if status == None:
        log_audit(None, "Signup Failed", endpoint="/signup", status="Failed", details={"email": email})
        return render_template("index.html",errMsg="Problem in user creation check data or try after some time")
    else:
        log_audit(None, "Signup Success", endpoint="/signup", status="Success", details={"email": email})
        return render_template("index.html",successMsg="User Created Successfully!")

@app.route("/logout")
def logout():
    log_audit(session.get('user_id'), "Logout", endpoint="/logout")
    session.pop('user_id',None)
    session.pop('user_name',None)
    return redirect(url_for("index"))

@app.route('/HR_Homepage', methods=['GET', 'POST'])
def HR_Homepage():
    return render_template("CompanyDashboard.html")
    
@app.route('/HR', methods=['GET', 'POST'])
def HR():
    if request.method == 'POST':
        response = request.form.get('response')
        if not response:
            return render_template('form.html', message="No response provided. Try Again !! ")
        if response == "777" or response == "111":
            # Always pass data and len for template JS
            return render_template("CompanyDashboard.html", data={}, len=0, errorMsg=None)
        else:
            return render_template('form.html', message="Incorrect Id. Try Again !! ")
    else:
        return render_template('form.html', message=None)
    


@app.route('/test')
def test():
    return "Connection Successful"




@app.route("/uploadResume", methods=['POST'])
def uploadResume():
    if 'user_id' in session and 'user_name' in session:
        try:
            file = request.files['resume']
            filename = secure_filename(file.filename)
            if file and allowedExtension(file.filename):
                temp = resumeFetchedData.find_one({"UserId":ObjectId(session['user_id'])},{"ResumeTitle":1})
                if temp == None:
                    print("HELLO")
                else:
                    print("hello")
                    resumeFetchedData.delete_one({"UserId":ObjectId(session['user_id'])})
                    os.remove(os.path.join(app.config['UPLOAD_FOLDER'],temp['ResumeTitle']))
                file.save(os.path.join(app.config['UPLOAD_FOLDER'],filename))
                print("Resume Uploaded")
                fname = "static/uploaded_resumes/"+filename
                print(fname)
                doc = fitz.open(fname)
                print("Resume taken as input")
                text_of_resume = " "
                for page in doc:
                    text_of_resume = text_of_resume + str(page.get_text())
                label_list=[]
                text_list = []
                dic = {}
                doc = nlp(text_of_resume)
                for ent in doc.ents:
                    label_list.append(ent.label_)
                    text_list.append(ent.text)
                print("Model work done")
                for i in range(len(label_list)):
                    if label_list[i] in dic:
                        dic[label_list[i]].append(text_list[i])
                    else:
                        dic[label_list[i] ]= [text_list[i]]
                print(dic)
                resume_data_annotated = ''
                for key, value in dic.items():
                    for val in value:
                        resume_data_annotated += val + " "
                resume_name = dic.get('NAME')
                if resume_name is not None:
                    value_name = resume_name[0]
                else:
                    value_name = None
                resume_linkedin = dic.get('LINKEDIN LINK')
                if resume_linkedin is not None:
                    value_linkedin = resume_linkedin[0]
                    value_linkedin = re.sub('\n', '',value_linkedin)
                else:
                    value_linkedin= None
                resume_skills = dic.get('SKILLS')
                if resume_skills is not None:                  
                    value_skills = resume_skills
                else:
                    value_skills = None
                resume_certificate = dic.get('CERTIFICATION')
                if resume_certificate is not None:
                    value_certificate = resume_certificate
                else:
                    value_certificate=None
                resume_workedAs = dic.get('WORKED AS')
                if resume_workedAs is not None:
                    value_workedAs = resume_workedAs
                else:
                    value_workedAs = None
                resume_experience = dic.get('YEARS OF EXPERIENCE')
                if resume_experience is not None:
                    value_experience = resume_experience
                else:
                    value_experience = None
                # Generate anonymized ID
                anonymized_id = str(uuid.uuid4())[:8]
                # Store anonymized_id with resume
                result = resumeFetchedData.insert_one({
                    "UserId":ObjectId(session['user_id']),
                    "anonymized_id": anonymized_id,
                    "Name":value_name,
                    "LINKEDIN LINK": value_linkedin,
                    "SKILLS": value_skills,
                    "CERTIFICATION": value_certificate,
                    "WORKED AS":value_workedAs,
                    "YEARS OF EXPERIENCE":value_experience,
                    "Appear":0,
                    "ResumeTitle":filename,
                    "ResumeAnnotatedData":resume_data_annotated,
                    "ResumeData":text_of_resume
                })                
                if result == None:
                    return render_template(
                        "EmployeeDashboard.html",
                        errorMsg=(
                            "<strong>Upload Failed:</strong> We couldn't save your resume due to a technical issue.<br>"
                            "Please try again in a few minutes. If the problem persists, contact <a href='mailto:support@cailo.co.zw'>support@cailo.co.zw</a>."
                        )
                    )
                else:
                    # Audit log for successful resume upload
                    log_audit(session.get('user_id'), "Resume Upload Success", endpoint="/uploadResume", status="Success", details={"anonymized_id": anonymized_id, "filename": filename})
                    # Show anonymized_id to user after upload
                    return render_template(
                        "EmployeeDashboard.html",
                        successMsg=(
                            f"Your resume was uploaded successfully!<br>"
                            f"<strong>Application ID:</strong> <span class='text-primary'>{anonymized_id}</span><br>"
                            "Our team will review your application and contact you if you are shortlisted.<br>"
                            "<span class='text-muted'>If you have questions, email <a href='mailto:support@cailo.co.zw'>support@cailo.co.zw</a>.</span>"
                        )
                    )
            else:
                return render_template(
                    "EmployeeDashboard.html",
                    errorMsg=(
                        "<strong>Invalid File Type:</strong> Please upload a PDF or DOCX resume only.<br>"
                        "If you need help, contact <a href='mailto:support@cailo.co.zw'>support@cailo.co.zw</a>."
                    )
                )
        except Exception as e:
            print("Exception Occured", e)
            log_audit(session.get('user_id'), "Resume Upload Failed", endpoint="/uploadResume", status="Failed", details={"error": str(e)})
            return render_template(
                "EmployeeDashboard.html",
                errorMsg=(
                    "<strong>Unexpected Error:</strong> An error occurred while uploading your resume.<br>"
                    "Please try again, or contact <a href='mailto:support@cailo.co.zw'>support@cailo.co.zw</a> for assistance."
                )
            )
    else:
        return render_template("index.html", errMsg="Login First")

# Helper function to deanonymize for ranking

def deanonymize_resume(anonymized_id):
    doc = resumeFetchedData.find_one({"anonymized_id": anonymized_id})
    if doc:
        return doc  # Return full user data for ranking
    return None


@app.route('/viewdetails', methods=['POST', 'GET'])
def viewdetails():
    anonymized_id = request.form['employee_id']
    log_audit(session.get('user_id'), "View Resume Details", target={"anonymized_id": anonymized_id}, endpoint="/viewdetails")
    doc = resumeFetchedData.find_one({"anonymized_id": anonymized_id})
    if doc:
        name = anonymized_id  # Show anonymized ID instead of real name
        linkedin_link = doc.get('LINKEDIN LINK', None)
        skills = doc.get('SKILLS', None)
        certificate = doc.get('CERTIFICATION', None)
        # Try to get job description PDF path
        job_pdf = doc.get('job_description_pdf', None)
        if not job_pdf:
            # Try to construct a default path if possible
            job_pdf = None
            job_folder = doc.get('job_folder', None)
            if job_folder:
                possible_path = f"/static/Job_Description/{job_folder}/job_description_data_analyst.pdf"
                job_pdf = possible_path
        return jsonify({'name': name, 'linkedin_link': linkedin_link, 'skills': skills, 'certificate': certificate, 'job_description_pdf': job_pdf})
    else:
        log_audit(session.get('user_id'), "View Resume Details Failed", target={"anonymized_id": anonymized_id}, endpoint="/viewdetails", status="Failed")
        return jsonify({'error': 'Resume not found'})


@app.route("/empSearch",methods=['POST'])
def empSearch():
    if request.method == 'POST':
        category = str(request.form.get('category'))
        log_audit(session.get('user_id'), "Search Job Category", endpoint="/empSearch", details={"category": category})
        TopEmployeers = None
        job_ids = []
        job_cursor = JOBS.find({"Job_Profile": category},{"_id": 1})
        for job in job_cursor:
            job_ids.append(job['_id'])
        TopEmployeers = Applied_EMP.find({"job_id": {"$in": job_ids}},{"user_id": 1, "Matching_percentage": 1}).sort([("Matching_percentage", -1)])
        if TopEmployeers == None:
            log_audit(session.get('user_id'), "Search Job Category Failed", endpoint="/empSearch", status="Failed", details={"category": category})
            return render_template("CompanyDashboard.html",errorMsg="Problem in Category Fetched")
        else:
            selectedResumes = []
            for i in TopEmployeers:
                resume_doc = resumeFetchedData.find_one({"UserId": ObjectId(i['user_id'])}, {"anonymized_id": 1})
                anonymized_id = resume_doc["anonymized_id"] if resume_doc and "anonymized_id" in resume_doc else "N/A"
                selectedResumes.append({"anonymized_id": anonymized_id, "matching_percentage": i.get("Matching_percentage", None)})
            log_audit(session.get('user_id'), "Search Job Category Success", endpoint="/empSearch", status="Success", details={"category": category, "results": len(selectedResumes)})
            print("len", len(selectedResumes))
            return render_template("CompanyDashboard.html",len = len(selectedResumes), data = selectedResumes)
           

@app.route('/audittrail')
def audittrail():
    entries = list(auditTrail.find().sort("timestamp", -1))
    # Convert MongoDB ObjectId and dicts to strings for display
    for entry in entries:
        entry["timestamp"] = entry["timestamp"].strftime('%Y-%m-%d %H:%M:%S') if "timestamp" in entry else ""
        entry["target"] = str(entry.get("target", ""))
        entry["details"] = str(entry.get("details", ""))
    return render_template("AuditTrail.html", audit_entries=entries)
    

def log_audit(user_id, action, target=None, status="Success", endpoint=None, details=None):
    entry = {
        "timestamp": datetime.utcnow(),
        "user_id": user_id,
        "action": action,
        "target": target,
        "ip": request.remote_addr,
        "status": status,
        "endpoint": endpoint,
        "details": details
    }
    auditTrail.insert_one(entry)


if __name__=="__main__":
    app.run(debug=True)