#include "PluginEditor.h"

static void setupKnob(juce::Slider& slider)
{
    slider.setSliderStyle(juce::Slider::Rotary);
    slider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 70, 20);
}

static void setupLabel(juce::Label& label, const juce::String& text)
{
    label.setText(text, juce::dontSendNotification);
    label.setJustificationType(juce::Justification::centred);
    label.setFont(juce::Font(13.0f));
}

static void setupGroupLabel(juce::Label& label, const juce::String& text)
{
    label.setText(text, juce::dontSendNotification);
    label.setJustificationType(juce::Justification::centred);
    label.setFont(juce::Font(16.0f, juce::Font::bold));
}

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& processor)
    : juce::AudioProcessorEditor(&processor), processorRef(processor)
{
    // Setup knobs
    setupKnob(delayTimeKnob);
    setupKnob(delayFeedbackKnob);
    setupKnob(delayMixKnob);
    setupKnob(reverbSizeKnob);
    setupKnob(reverbDampingKnob);
    setupKnob(reverbMixKnob);

    // Setup parameter labels
    setupLabel(delayTimeLabel,     "Delay Time");
    setupLabel(delayFeedbackLabel, "Feedback");
    setupLabel(delayMixLabel,      "Delay Mix");
    setupLabel(reverbSizeLabel,    "Size");
    setupLabel(reverbDampingLabel, "Damping");
    setupLabel(reverbMixLabel,     "Reverb Mix");

    // Setup group labels
    setupGroupLabel(delayGroupLabel,  "Delay");
    setupGroupLabel(reverbGroupLabel, "Reverb");

    // Add all to editor
    addAndMakeVisible(delayGroupLabel);
    addAndMakeVisible(reverbGroupLabel);

    addAndMakeVisible(delayTimeKnob);
    addAndMakeVisible(delayFeedbackKnob);
    addAndMakeVisible(delayMixKnob);
    addAndMakeVisible(delayTimeLabel);
    addAndMakeVisible(delayFeedbackLabel);
    addAndMakeVisible(delayMixLabel);

    addAndMakeVisible(reverbSizeKnob);
    addAndMakeVisible(reverbDampingKnob);
    addAndMakeVisible(reverbMixKnob);
    addAndMakeVisible(reverbSizeLabel);
    addAndMakeVisible(reverbDampingLabel);
    addAndMakeVisible(reverbMixLabel);

    // Create attachments BEFORE setSize() (which triggers resized())
    delayTimeAttach    = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "delayTime",     delayTimeKnob);
    delayFeedbackAttach = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "delayFeedback", delayFeedbackKnob);
    delayMixAttach      = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "delayMix",      delayMixKnob);
    reverbSizeAttach    = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "reverbSize",    reverbSizeKnob);
    reverbDampingAttach = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "reverbDamping", reverbDampingKnob);
    reverbMixAttach     = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
                            processorRef.apvts, "reverbMix",     reverbMixKnob);

    setSize(600, 300);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colour(0xff2b2b2b));

    // Draw dividing line between sections
    g.setColour(juce::Colours::grey);
    g.drawLine(300.0f, 10.0f, 300.0f, 290.0f, 1.5f);
}

void VstAiDemoAudioProcessorEditor::resized()
{
    const int width      = getWidth();
    const int height     = getHeight();
    const int halfW      = width / 2;
    const int knobSize   = 90;
    const int labelH     = 18;
    const int groupH     = 28;
    const int topPad     = 10;
    const int knobTopY   = topPad + groupH + 10;
    const int labelTopY  = knobTopY + knobSize + 4;

    // ---- Delay group (left half) ----
    delayGroupLabel.setBounds(0, topPad, halfW, groupH);

    const int delaySpacing = halfW / 3;
    for (int i = 0; i < 3; ++i)
    {
        int cx = i * delaySpacing + (delaySpacing - knobSize) / 2;
        if (i == 0)
        {
            delayTimeKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            delayTimeLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
        else if (i == 1)
        {
            delayFeedbackKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            delayFeedbackLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
        else
        {
            delayMixKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            delayMixLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
    }

    // ---- Reverb group (right half) ----
    reverbGroupLabel.setBounds(halfW, topPad, halfW, groupH);

    const int reverbSpacing = halfW / 3;
    for (int i = 0; i < 3; ++i)
    {
        int cx = halfW + i * reverbSpacing + (reverbSpacing - knobSize) / 2;
        if (i == 0)
        {
            reverbSizeKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            reverbSizeLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
        else if (i == 1)
        {
            reverbDampingKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            reverbDampingLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
        else
        {
            reverbMixKnob.setBounds(cx, knobTopY, knobSize, knobSize);
            reverbMixLabel.setBounds(cx, labelTopY, knobSize, labelH);
        }
    }

    juce::ignoreUnused(height);
}
