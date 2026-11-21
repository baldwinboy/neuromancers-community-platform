---
slug: care-provider-application
title: Care Provider Application
page_type: StandardFormPage
audience:
  - authenticated
  - is_not_peer
audience_denied: redirect
audience_denied_destination: /dashboard/
source: provided
fields:
  - name: name
    label: Your Name/s
    type: singleline
    required: true
  - name: pronouns
    label: Pronouns
    type: singleline
    required: false
  - name: location
    label: Location
    type: singleline
    required: true
  - name: date_of_birth
    label: Date of Birth
    type: date
    required: true
  - name: account_email
    label: Your Account Email
    type: email
    required: true
    help_text: You'll receive confirmation and updates to this email.
  - name: account_username
    label: Care Network Username
    type: singleline
    required: true
  - name: heard_about
    label: Where did you hear about Our Care Network?
    type: radio
    required: true
    choices:
      - Internet Search
      - Instagram
      - Word of Mouth
      - Other
  - name: terms_agreement
    label: I agree to the Care Provider Terms
    type: checkbox
    required: true
  - name: care_work_options
    label: Choose the option/s which best describe your care work.
    type: checkboxes
    required: true
    choices:
      - Peer Supporter or Mentor
      - Wellbeing Coach
      - Non-Clinical Counsellor
      - Herbalist
      - Doula, or Birthworker
      - Conflict + Accountability Mediator
      - Somatic Practitioner
      - Spiritual Practitioner
      - Death Doula
      - Indigenous Healer
      - Non-Clinical Therapist
      - Nutritionist
      - Personal Trainer, or Fitness Coach
      - Other
  - name: lived_experience
    label: Who are you? What lived experience do you bring to Our Care Network?
    type: multiline
    required: true
  - name: approach
    label: How do you approach your care work? How would you describe the work you do in your own words?
    type: multiline
    required: true
  - name: training
    label: How have you developed your knowledge and expertise?
    type: multiline
    required: true
  - name: experience
    label: What experience do you have in practicing this care work?
    type: multiline
    required: true
  - name: experience_links
    label: Links or evidence
    type: multiline
    required: false
  - name: experience_files
    label: Supporting files
    type: attachments
    required: false
    upload_handler: configured upload handler
  - name: neu_values
    label: What about NEUROMANCERS' work and values speaks to you?
    type: multiline
    required: true
sections:
  - audience: no_peer_application
    title: Application form
  - audience: peer_application_pending
    title: Pending
    copy: content/peer-application-pending.md
  - audience: peer_application_additional_information_needed
    title: Additional information needed
    copy: content/peer-application-additional-information-needed.md
  - audience: peer_application_rejected
    title: Rejected
    copy: content/peer-application-rejected.md
success_page:
  slug: care-provider-application-received
  copy: content/peer-application-received.md
constants:
  terms_url: CARE_PROVIDER_TERMS_URL
  support_email: PEER_APPLICATION_SUPPORT_EMAIL
---

# Care Provider Application

Thank you for your interest in joining Our Care Network!

Before completing the form, please ensure you have created an account and noted your chosen username. If accepted, we will upgrade your existing account to enable Care Provider features.

We accept applications from a variety of Care Providers, including peer supporters, herbalists, non-clinical therapists, doulas, and more. Care Providers on our Network provide remote-only 1:1 and group offerings.

You're very welcome to use bullet points to complete this application. We're looking at substance and clarity - not format!

We recommend saving your answers offline. This application is best completed on a laptop. If you have any questions please email support@ourcarenetwork.org [EMAIL MAY NEED TO BE CHANGED LATER] before applying.


## Your Details

Your Name*

Pronouns

Location*

Date of Birth*

Your Account Email*

Care Network Username*

You'll receive confirmation and updates to this email.

Where did you hear about Our Care Network?*

Internet Search

Instagram

Word of Mouth

Other

Care Provider Terms* [link will need to be changed later!]

Our terms require you to follow NEUROMANCERS' consent-led safeguarding policy. You are recognised as independent from NEUROMANCERS and are responsible for your own finances, including tax.

Please read the terms in full.

[signature or other ‘agree to terms’]


## Your Application

Choose the option/s which best describe your care work.* [MULTI SELECT]

Peer Supporter or Mentor

Wellbeing Coach

Non-Clinical Counsellor

Herbalist

Doula, or Birthworker

Conflict + Accountability Mediator

Somatic Practitioner

Spiritual Practitioner

Death Doula

Indigenous Healer

Non-Clinical Therapist

Nutritionist

Personal Trainer, or Fitness Coach

Other


Who are you? What lived experience do you bring to Our Care Network?*

All Care Providers have lived experience aligning with the communities they serve. For example, yoga classes for chronically ill people led by a chronically ill Care Provider. Or, a space for Black poets facilitated by Black poets.





How do you approach your care work? How would you describe the work you do in your own words?*

You can use this space to outline the modalities, political framing, lived experiences, and cultural contexts which inform your work, alongside describing your practice in your own words.



How have you developed your knowledge and expertise?*

Please share how you have developed knowledge and expertise in your modalities of choice. Include degrees, qualifications, certificates, training, and alternative/informal learning.




What experience do you have in practicing this care work?*

Please evidence practical experience you have in offering and delivering safe and effective support. Include the number of hours, the communities served, and the formal or informal context of the care that was delivered. You may provide public links [or upload files?] to support your claims.

[WRITING BOX AND SEPARATE BOX FOR LINKS OR FILE UPLOAD IF POSSIBLE]





What about NEUROMANCERS' work and values speaks to you?*

NEUROMANCERS is the organisation hosting the Our Care Network project. NEUROMANCERS is a peer-led organisation providing autonomous, abolitionist, and accessible mental health care for and by the neurodivergent+ community. Please refer to our main website for guidance on our programming.
