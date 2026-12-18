"""
Seattle Academy Official Pedagogical Monitoring & Quality Assurance Rubrics
Transcribed from the official Seattle Academy evaluation instruments:
1. Student Performance & Bi-Weekly Monitoring Rubric (E, S, N, P)
2. Formative Assessment Design in Lesson Planning Rubric (5 Criteria, 1-4 Scale)
3. Formative Assessment Practice in Lesson Plan Implementation (Classroom Observation) (4 Criteria, 1-4 Scale)
4. Teachers' Exam/Test Construction, Analysis, Interpretation & Remediation Rubric (9 Criteria, 1-4 Scale)
"""

# ==============================================================================
# 1. STUDENT PERFORMANCE MONITORING RUBRIC (Lesson & Bi-Weekly Tracking)
# ==============================================================================

STUDENT_PERFORMANCE_RATINGS = {
    'E': {
        'code': 'E',
        'label': 'Excellent',
        'points': 4,
        'badge_class': 'bg-emerald-100 text-emerald-800 border-emerald-300',
        'description': 'Exceeds standard expectations; role model in engagement and progress.'
    },
    'S': {
        'code': 'S',
        'label': 'Satisfactory',
        'points': 3,
        'badge_class': 'bg-blue-100 text-blue-800 border-blue-300',
        'description': 'Meets expected learning, punctuality, and task completion standards.'
    },
    'N': {
        'code': 'N',
        'label': 'Need Improvement',
        'points': 2,
        'badge_class': 'bg-amber-100 text-amber-800 border-amber-300',
        'description': 'Below expected standard; requires academic intervention or extra support.'
    },
    'P': {
        'code': 'P',
        'label': 'Poor',
        'points': 1,
        'badge_class': 'bg-rose-100 text-rose-800 border-rose-300',
        'description': 'Significantly below standard; urgent remediation and parent contact required.'
    }
}

STUDENT_RUBRIC_CRITERIA = [
    {
        'key': 'attendance',
        'name': 'Attendance',
        'descriptors': {
            '4': 'Consistently attends class; no absences per term.',
            '3': 'Attends class regularly; 1 absence per term.',
            '2': 'Occasionally misses class; 2 absences per term.',
            '1': 'Frequently misses class; more than 3 absences per term.'
        }
    },
    {
        'key': 'punctuality',
        'name': 'Punctuality',
        'descriptors': {
            '4': 'Arrives on time for every class; demonstrates commitment to being present and ready to learn.',
            '3': 'Arrives on time most days; late to class 1 time per term; generally prepared for class.',
            '2': 'Occasionally late; arrives late to class 2 times per term; may need reminders to be prepared.',
            '1': 'Frequently late; arrives late to class 3 or more times per term; often unprepared for class.'
        }
    },
    {
        'key': 'learning_participation',
        'name': 'Learning Participation',
        'descriptors': {
            '4': 'Actively participates in all questions raised from teacher & students and group works, consistently contributing ideas and engaging with peers and the material.',
            '3': 'Participates in most questions raised from teacher & students, and often contributes ideas and engages with peers, though not always consistently.',
            '2': 'Participates in some class activities but may be passive or hesitant to contribute.',
            '1': 'Rarely participates in class; does not contribute ideas or engage with peers, and shows disrespect towards others\' contributions.'
        }
    },
    {
        'key': 'homework_class_activities',
        'name': 'Homework / Class Activities',
        'descriptors': {
            '4': 'Always completes class/home assignments on time and in full.',
            '3': 'Completes most class/home assignments on time.',
            '2': 'Occasionally misses deadlines or submits incomplete work.',
            '1': 'Rarely completes class/homework or consistently misses deadlines.'
        }
    },
    {
        'key': 'learning_progress',
        'name': 'Learning Progress',
        'descriptors': {
            '4': 'Consistently demonstrates advanced understanding of concepts, effectively applies skills, shows ability to analyze and solve complex problems, and actively applies feedback to improve.',
            '3': 'Shows solid understanding of key concepts, can solve problems independently in familiar situations and acts on feedback but may need support with advanced tasks.',
            '2': 'Shows basic understanding of concepts & emerging skills; struggles to apply knowledge in new contexts, can solve problems with guidance; shows some initiative on feedback to make progress.',
            '1': 'Lacks understanding of key concepts; limited skill development; unable to perform basic tasks independently, and relies heavily on teacher support and guidance.'
        }
    }
]


# ==============================================================================
# 2. RUBRIC FOR EVALUATING FORMATIVE ASSESSMENT DESIGN IN LESSON PLANNING
# ==============================================================================

FORMATIVE_DESIGN_RUBRIC = {
    'title': 'Rubric for Evaluating Formative Assessment Design in Lesson Planning',
    'code': 'LESSON_PLAN_DESIGN',
    'max_score': 20,
    'criteria': [
        {
            'key': 'alignment_with_learning_objectives',
            'name': 'Alignment with Learning Objectives (Different level of learning taxonomy)',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'The assessment tasks are thoroughly aligned with learning objectives that address a full range of cognitive levels, from basic recall to higher-order thinking skills.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'The assessment is aligned with most objectives, addressing a range of cognitive levels, but may not fully include the highest cognitive domains.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'The assessment addresses basic levels of cognition (e.g., remembering, understanding) but has limited focus on higher-order thinking.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'The assessment tasks are mostly focused on recall or understanding, with no tasks targeting higher-order cognitive skills.'
                }
            }
        },
        {
            'key': 'coverage_of_lower_order_thinking',
            'name': 'Coverage of Lower-Order Thinking Skills',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'The assessment includes questions or tasks that target foundational cognitive skills like remembering and understanding, ensuring mastery of basic content knowledge.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'The assessment includes several tasks focused on lower-order skills but may not fully explore understanding or application.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'The assessment focuses on lower-order skills but may be overly dependent on rote recall with little emphasis on understanding.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'The assessment focuses only on recall, with no consideration of understanding or application of basic knowledge.'
                }
            }
        },
        {
            'key': 'coverage_of_higher_order_thinking',
            'name': 'Coverage of Higher-Order Thinking Skills',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'The assessment effectively incorporates tasks requiring analyzing, evaluating, and creating, challenging students to apply knowledge critically and creatively.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'The assessment includes some tasks requiring analysis and evaluation but may not fully challenge students to create or synthesize new ideas.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'The assessment includes minimal tasks involving higher-order thinking, with limited opportunities for critical thinking or creativity.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'The assessment lacks tasks that challenge students to think critically, evaluate, or create, remaining focused on lower cognitive levels.'
                }
            }
        },
        {
            'key': 'differentiation_of_cognitive_levels',
            'name': 'Differentiation of Cognitive Levels',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'The assessment includes a well-balanced mix of tasks across multiple cognitive levels (e.g., recall, application, evaluation), ensuring that students are assessed at varying levels of difficulty.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'The assessment addresses multiple cognitive levels but may lean more heavily toward either lower- or higher-order tasks.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'The assessment is somewhat imbalanced, focusing more on either lower-order or higher-order thinking without adequately covering both.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'The assessment tasks are heavily skewed toward one cognitive level, either too simplistic or too complex, without progression or balance.'
                }
            }
        },
        {
            'key': 'variety_of_question_types',
            'name': 'Variety of Question Types',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'A wide variety of question types (e.g., multiple-choice for recall, short answers for understanding, essays for evaluation) is used, targeting different cognitive levels.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'The assessment uses multiple question types but may not fully align each type with the intended cognitive level.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'The assessment uses a limited variety of question types, often missing opportunities to assess a range of cognitive skills.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'The assessment uses only one or two question types, with no consideration of how different types measure various cognitive skills.'
                }
            }
        }
    ]
}


# ==============================================================================
# 3. RUBRIC FOR EVALUATING FORMATIVE ASSESSMENT PRACTICE IN LESSON IMPLEMENTATION
# ==============================================================================

FORMATIVE_PRACTICE_RUBRIC = {
    'title': 'Rubric for Evaluating Formative Assessment Practice in Lesson Plan Implementation',
    'code': 'LESSON_IMPLEMENTATION',
    'max_score': 16,
    'criteria': [
        {
            'key': 'engagement_in_assessment',
            'name': 'Engagement in Assessment',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Students are highly engaged in the formative assessment process (self-assessment, peer assessment, reflections) and take ownership of their learning.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Students are engaged in some aspects of formative assessment, but they may not have the opportunity for self-assessment or reflection.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Students are somewhat passive in the assessment process, and engagement in self-assessment is limited.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Students are not actively engaged in the formative assessment process, with little opportunity for involvement or reflection.'
                }
            }
        },
        {
            'key': 'feedback_for_students_parents',
            'name': 'Feedback for Students & Parents',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Feedback is immediate, clear, specific, and actionable, guiding students on how to improve in real-time.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Feedback is timely and useful, but may not be as specific or immediate to allow for immediate application.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Feedback is delayed or lacks sufficient detail for students to make meaningful improvements during the lesson.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Feedback is minimal, vague, or absent, leaving students unclear on how to improve.'
                }
            }
        },
        {
            'key': 'use_of_data_monitoring_progress',
            'name': 'Use of Data: Monitoring Student Progress',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Formative assessments provide a clear picture of each student\'s progress over time, allowing for ongoing tracking and individualized support.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Assessment data is used to track student progress, though the tracking may be more general or applied inconsistently.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Tracking of student progress is done inconsistently or provides a limited picture of student growth.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Little to no effort is made to track student progress through formative assessments, resulting in a lack of targeted support.'
                }
            }
        },
        {
            'key': 'use_of_data_informing_future_lessons',
            'name': 'Use of Data: Informing Future Lesson Plans',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Data from formative assessments is systematically analyzed and used to inform future lesson planning, ensuring alignment with student needs.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Formative assessment data is used to plan future lessons, though the connection between the data and future planning could be stronger.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Limited use of assessment data to inform future lesson planning; future lessons may not fully reflect the needs identified.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'No evidence of formative assessment data being used to inform future lesson planning, resulting in a lack of responsiveness to student needs.'
                }
            }
        }
    ]
}


# ==============================================================================
# 4. RUBRIC FOR EVALUATING TEACHERS' EXAM/TEST CONSTRUCTION & REMEDIATION
# ==============================================================================

EXAM_EVALUATION_RUBRIC = {
    'title': 'Rubric for Evaluating Teachers\' Exam/Test Construction, Analysis, Interpretation, and Use of Exam Results',
    'code': 'EXAM_CONSTRUCTION',
    'max_score': 36,
    'criteria': [
        {
            'key': 'alignment_with_learning_objectives',
            'name': 'Alignment with Learning Objectives',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Exam items are perfectly aligned with curriculum objectives and comprehensively cover the material taught.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Most items align with learning objectives, covering the key content.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Some items are aligned, but there are gaps in content coverage.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Little to no alignment with learning objectives; significant gaps in content.'
                }
            }
        },
        {
            'key': 'variety_of_question_types',
            'name': 'Variety of Question Types',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Uses a wide range of question types that assess different cognitive levels and skills.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Includes a moderate variety of question types with some balance between cognitive levels.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Limited variety, mostly lower-level questions (recall-based).'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Only one type of question is used, largely assessing basic recall.'
                }
            }
        },
        {
            'key': 'appropriate_difficulty_level',
            'name': 'Appropriate Difficulty Level',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Test reflects a balanced range of difficulty, challenging but appropriate for students\' abilities.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Generally appropriate but slightly leaning toward too easy or too difficult.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Test is mostly too easy or difficult for the students\' level.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Difficulty level is highly inappropriate, either too hard or too easy.'
                }
            }
        },
        {
            'key': 'item_analysis',
            'name': 'Item Analysis',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Thorough item analysis conducted (difficulty index, discrimination index, etc.), with clear identification of problem items.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Basic item analysis performed, identifying major issues with some exam questions.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Minimal item analysis conducted, with limited recognition of item performance.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'No item analysis conducted, or no attempt to identify poorly performing questions.'
                }
            }
        },
        {
            'key': 'performance_analysis',
            'name': 'Performance Analysis',
            'levels': {
                '4': {
                    'title': 'Above 90 score (4)',
                    'text': 'Above 90 score: Class mastery exceeds benchmarks; deep analysis of student performance tiers.'
                },
                '3': {
                    'title': 'Above 70 score (3)',
                    'text': 'Above 70 score: Solid class performance; identifies student cohorts above and below passing.'
                },
                '2': {
                    'title': 'Above 50 score (2)',
                    'text': 'Above 50 score: Marginal performance; basic breakdown of scores without root-cause depth.'
                },
                '1': {
                    'title': 'Below 50 (1)',
                    'text': 'Below 50: Poor overall class score; no performance distribution or tiering conducted.'
                }
            }
        },
        {
            'key': 'feedback_to_students_parents',
            'name': 'Feedback to Students & Parents',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Provides timely, constructive, and detailed feedback to students, helping them understand their performance and how to improve.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Provides timely and constructive feedback, though it could be more detailed or actionable.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Provides feedback, but it may be delayed, incomplete, or lacking in actionable advice.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Feedback is minimal, unclear, or not provided at all.'
                }
            }
        },
        {
            'key': 'instructional_adjustments',
            'name': 'Instructional Adjustments',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Uses exam results to make targeted adjustments to instruction, addressing areas where students struggled.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Makes some adjustments to instruction based on results, though changes are not always targeted.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Minimal changes made to instruction based on exam results, with little impact on future teaching.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'No instructional adjustments made based on exam results, or changes are not aligned with needs.'
                }
            }
        },
        {
            'key': 'remediation',
            'name': 'Remediation',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Provides specific opportunities for both remediation (for struggling students) and enrichment (for advanced students) based on results.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Provides general opportunities for remediation and enrichment, though not consistently based on exam data.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Limited opportunities for remediation or enrichment based on exam results.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'No opportunities for remediation or enrichment provided based on exam performance.'
                }
            }
        },
        {
            'key': 'data_driven_decision_making',
            'name': 'Data-Driven Decision-Making',
            'levels': {
                '4': {
                    'title': 'Excellent (4)',
                    'text': 'Regularly uses data from exam results to inform instructional planning, curriculum adjustments, and future assessments.'
                },
                '3': {
                    'title': 'Proficient (3)',
                    'text': 'Occasionally uses exam data to inform planning and instruction, though not consistently.'
                },
                '2': {
                    'title': 'Needs Improvement (2)',
                    'text': 'Rarely uses exam data to guide instructional decisions or curriculum adjustments.'
                },
                '1': {
                    'title': 'Poor (1)',
                    'text': 'Does not use exam data for instructional planning, or no changes are evident.'
                }
            }
        }
    ]
}

ALL_TEACHER_RUBRICS = {
    'LESSON_PLAN_DESIGN': FORMATIVE_DESIGN_RUBRIC,
    'LESSON_IMPLEMENTATION': FORMATIVE_PRACTICE_RUBRIC,
    'EXAM_CONSTRUCTION': EXAM_EVALUATION_RUBRIC,
}

def calculate_rubric_performance_level(percentage: float) -> str:
    """Computes qualitative performance level from percentage score."""
    if percentage >= 90.0:
        return 'Excellent'
    elif percentage >= 75.0:
        return 'Proficient'
    elif percentage >= 60.0:
        return 'Needs Improvement'
    else:
        return 'Poor'
